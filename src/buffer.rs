//! Matching records split by a one-byte separator, without the GIL.

use globstar::Glob;
use pyo3::buffer::PyBuffer;
use pyo3::exceptions::{PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::types::{PyBytes, PyString};
use rayon::prelude::*;
use std::num::NonZeroUsize;

/// Below this, `threads=None` stays on the calling thread (M4 Pro: ~48 KiB).
const AUTO_MIN_BYTES: usize = 64 * 1024;

/// The smallest chunk `threads=None` hands out, up to four per worker.
const AUTO_MIN_CHUNK: usize = 16 * 1024;
const CHUNKS_PER_THREAD: usize = 4;

pub fn separator(sep: &[u8]) -> PyResult<u8> {
    match sep {
        [b] => Ok(*b),
        _ => Err(PyValueError::new_err("sep must be exactly one byte")),
    }
}

/// Run `f` over `data` without the GIL; only non-`bytes` buffers are copied.
pub fn with_bytes<R: Send>(
    py: Python<'_>,
    data: &Bound<'_, PyAny>,
    f: impl FnOnce(&[u8]) -> R + Send,
) -> PyResult<R> {
    if let Ok(b) = data.cast::<PyBytes>() {
        let buf = b.as_bytes();
        return Ok(py.detach(|| f(buf)));
    }
    if data.is_instance_of::<PyString>() {
        return Err(PyTypeError::new_err(
            "data must be a bytes-like object, not str: encode it first",
        ));
    }
    let Ok(view) = PyBuffer::<u8>::get(data) else {
        let name = data.get_type().name()?;
        return Err(PyTypeError::new_err(format!(
            "data must be a bytes-like object, not {name}"
        )));
    };
    let copy = view.to_vec(py)?;
    drop(view);
    Ok(py.detach(|| f(&copy)))
}

/// Split `buf` into at most `parts` pieces without cutting a record in two.
fn chunks(buf: &[u8], sep: u8, parts: usize) -> Vec<&[u8]> {
    let mut out = Vec::with_capacity(parts);
    let mut start = 0;
    for k in 1..parts {
        let at = (buf.len() * k / parts).max(start);
        match memchr::memchr(sep, &buf[at..]) {
            Some(i) => {
                let end = at + i + 1;
                out.push(&buf[start..end]);
                start = end;
            }
            None => break,
        }
    }
    if start < buf.len() || out.is_empty() {
        out.push(&buf[start..]);
    }
    out
}

/// Call `f` on every record of `chunk`.
#[inline]
fn records(chunk: &[u8], sep: u8, mut f: impl FnMut(&[u8])) {
    let mut start = 0;
    for i in memchr::memchr_iter(sep, chunk) {
        f(&chunk[start..i]);
        start = i + 1;
    }
    if start < chunk.len() {
        f(&chunk[start..]);
    }
}

/// The chunks to hand out, or `None` to stay on this thread.
fn plan(
    buf: &[u8],
    sep: u8,
    threads: Option<NonZeroUsize>,
) -> Option<Vec<&[u8]>> {
    let parts = match threads.map(NonZeroUsize::get) {
        Some(1) => return None,
        Some(n) => n,
        None if buf.len() < AUTO_MIN_BYTES => return None,
        None => (buf.len() / AUTO_MIN_CHUNK)
            .clamp(2, rayon::current_num_threads() * CHUNKS_PER_THREAD),
    };
    // At most `parts` chunks run at once, which caps `threads=n` at n threads.
    let pieces = chunks(buf, sep, parts);
    (pieces.len() > 1).then_some(pieces)
}

fn mask_serial(glob: &Glob, chunk: &[u8], sep: u8) -> Vec<u8> {
    let mut out = Vec::new();
    records(chunk, sep, |r| out.push(u8::from(glob.is_match(r))));
    out
}

pub fn mask(
    glob: &Glob,
    buf: &[u8],
    sep: u8,
    threads: Option<NonZeroUsize>,
) -> Vec<u8> {
    match plan(buf, sep, threads) {
        None => mask_serial(glob, buf, sep),
        Some(parts) => parts
            .par_iter()
            .map(|c| mask_serial(glob, c, sep))
            .collect::<Vec<_>>()
            .concat(),
    }
}

pub fn count(
    glob: &Glob,
    buf: &[u8],
    sep: u8,
    threads: Option<NonZeroUsize>,
) -> usize {
    let one = |chunk: &[u8]| {
        let mut n = 0;
        records(chunk, sep, |r| n += usize::from(glob.is_match(r)));
        n
    };
    match plan(buf, sep, threads) {
        None => one(buf),
        Some(parts) => parts.par_iter().map(|c| one(c)).sum(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn all_records(buf: &[u8]) -> Vec<Vec<u8>> {
        let mut out = Vec::new();
        records(buf, b'\n', |r| out.push(r.to_vec()));
        out
    }

    #[test]
    fn trailing_separator_does_not_add_a_record() {
        assert_eq!(all_records(b"a\nb\n"), all_records(b"a\nb"));
        assert_eq!(all_records(b"a\n\nb").len(), 3);
        assert!(all_records(b"").is_empty());
        assert_eq!(all_records(b"\n"), vec![Vec::<u8>::new()]);
    }

    #[test]
    fn chunks_keep_records_whole() {
        let buf: Vec<u8> = (0..1000)
            .flat_map(|i| format!("dir/{i}.rs\n").into_bytes())
            .collect();
        for parts in [1, 2, 3, 7, 64, 5000] {
            let pieces = chunks(&buf, b'\n', parts);
            assert_eq!(pieces.concat(), buf);
            let mut n = 0;
            for p in &pieces {
                n += all_records(p).len();
                assert!(
                    p.is_empty()
                        || p.ends_with(b"\n")
                        || std::ptr::eq(*p, *pieces.last().unwrap())
                );
            }
            assert_eq!(n, 1000);
        }
    }

    #[test]
    fn parallel_matches_serial() {
        let glob = Glob::new("dir/*7.rs").unwrap();
        let buf: Vec<u8> = (0..100_000)
            .flat_map(|i| format!("dir/{i}.rs\0").into_bytes())
            .collect();
        let want = mask_serial(&glob, &buf, 0);
        assert_eq!(count(&glob, &buf, 0, NonZeroUsize::new(1)), 10_000);
        for t in [None, NonZeroUsize::new(2), NonZeroUsize::new(8)] {
            assert_eq!(mask(&glob, &buf, 0, t), want);
            assert_eq!(count(&glob, &buf, 0, t), 10_000);
        }
    }
}
