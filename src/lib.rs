//! Python bindings for the `globstar` and `globstar-walk` crates.

mod buffer;

use globstar::error::{MAX_BRACE_NESTING, MAX_PATTERN_LEN};
use globstar::{
    CompileOptions, DirMatch, Glob as RGlob, GlobError as RGlobError,
};
use globstar_walk::{Walk, WalkError as RWalkError, WalkOptions};
use pyo3::create_exception;
use pyo3::exceptions::{PyException, PyTypeError, PyValueError};
use pyo3::prelude::*;
use pyo3::sync::PyOnceLock;
use pyo3::types::{PyBytes, PyList, PyString, PyTuple};
use pyo3::{IntoPyObjectExt, PyTypeInfo};
use std::borrow::Cow;
use std::ffi::OsString;
use std::num::NonZeroUsize;
use std::path::PathBuf;

create_exception!(
    globstar,
    GlobError,
    PyValueError,
    "A pattern that does not compile."
);
create_exception!(
    globstar,
    WalkError,
    PyException,
    "A walk that could not run or finish."
);

/// The `str` objects of `obj`: one `str`, or an iterable of `str`.
fn strs<'py>(
    obj: &Bound<'py, PyAny>,
    what: &str,
) -> PyResult<Vec<Bound<'py, PyString>>> {
    if let Ok(s) = obj.cast::<PyString>() {
        return Ok(vec![s.clone()]);
    }
    if obj.is_instance_of::<PyBytes>() {
        return Err(PyTypeError::new_err(format!(
            "{what} must be str or an iterable of str, not bytes"
        )));
    }
    obj.try_iter()?
        .map(|item| Ok(item?.cast_into::<PyString>()?))
        .collect()
}

/// The text of each of `strs`, borrowed from the Python objects.
fn texts<'a>(strs: &'a [Bound<'_, PyString>]) -> PyResult<Vec<&'a str>> {
    strs.iter().map(|s| s.to_str()).collect()
}

/// `byte` as an index into `text` as Python counts it, in code points.
fn char_index(text: &str, byte: usize) -> usize {
    text.get(..byte).map_or(byte, |head| head.chars().count())
}

/// How a code point is shown in a message.
fn show(c: char) -> String {
    match u32::from(c) {
        0x21..0x7f => c.to_string(),
        n @ ..0x80 => format!("\\x{n:02x}"),
        n @ ..0xa0 => format!("\\u{{{n:x}}}"),
        _ => c.to_string(),
    }
}

/// An exception of type `T` with `message`, and each of `attrs` set on it.
fn exception<'py, T: PyTypeInfo, const N: usize>(
    py: Python<'py>,
    message: String,
    attrs: [(&str, Bound<'py, PyAny>); N],
) -> PyResult<PyErr> {
    let err = PyErr::new::<T, _>(message);
    for (name, value) in attrs {
        err.value(py).setattr(name, value)?;
    }
    Ok(err)
}

/// A `GlobError` for `e`, with the JS package's message and fields.
fn glob_error(py: Python<'_>, e: &RGlobError, members: &[&str]) -> PyErr {
    try_glob_error(py, e, members).unwrap_or_else(|e| e)
}

fn try_glob_error(
    py: Python<'_>,
    e: &RGlobError,
    members: &[&str],
) -> PyResult<PyErr> {
    use RGlobError::*;
    let (member, root) = match e {
        InMember { index, error } => (Some(*index), error.root()),
        e => (None, e),
    };
    // `at` counts code points, as Python indexes a str.
    let text = members.get(member.unwrap_or(0)).copied().unwrap_or("");
    let at = match *root {
        UnterminatedClass { at }
        | UnterminatedBrace { at }
        | EscapedSeparator { at }
        | InvalidRange { at, .. } => Some(char_index(text, at)),
        _ => None,
    };
    let pos = at.unwrap_or_default();
    let (kind, message) = match root {
        Empty => ("Empty", "empty pattern".to_owned()),
        UnterminatedClass { .. } => (
            "UnterminatedClass",
            format!(
                "unterminated character class at position {pos}: \
                 no `]` before a `/` or the end of the pattern"
            ),
        ),
        UnterminatedBrace { .. } => (
            "UnterminatedBrace",
            format!("unterminated brace expansion at position {pos}"),
        ),
        TrailingBackslash => (
            "TrailingBackslash",
            "pattern ends with lone backslash".to_owned(),
        ),
        EscapedSeparator { .. } => (
            "EscapedSeparator",
            format!("escaped separator `\\/` at position {pos}"),
        ),
        InvalidRange { low, high, .. } => (
            "InvalidRange",
            format!(
                "invalid character class range `{}-{}` at position {pos}: \
                 the end is below the start",
                show(*low),
                show(*high)
            ),
        ),
        TooLong { len, max } => {
            ("TooLong", format!("pattern too long: {len} > {max}"))
        }
        BraceNestingTooDeep { max } => (
            "BraceNestingTooDeep",
            format!("brace nesting exceeds limit {max}"),
        ),
        EmptyPatternSet => (
            "EmptyPatternSet",
            "Glob requires at least one pattern".to_owned(),
        ),
        NegatedInUnion { index, pattern } => (
            "NegatedInUnion",
            format!(
                "negated pattern {} at index {index} is not allowed \
                 in a list: drop the `!` and keep the excludes \
                 in a list of their own",
                PyString::new(py, pattern).repr()?
            ),
        ),
        other => ("Unknown", other.to_string()),
    };
    let message = match member {
        Some(i) => format!("pattern {i}: {message}"),
        None => message,
    };
    let (len, max) = match *root {
        TooLong { len, max } => (Some(len), Some(max)),
        BraceNestingTooDeep { max } => (None, Some(max)),
        _ => (None, None),
    };
    let (low, high) = match *root {
        InvalidRange { low, high, .. } => {
            (Some(u32::from(low)), Some(u32::from(high)))
        }
        _ => (None, None),
    };
    let (index, pattern) = match root {
        NegatedInUnion { index, pattern } => {
            (Some(*index), Some(pattern.as_str()))
        }
        _ => (member, None),
    };
    exception::<GlobError, _>(
        py,
        message,
        [
            ("kind", kind.into_bound_py_any(py)?),
            ("at", at.into_bound_py_any(py)?),
            ("len", len.into_bound_py_any(py)?),
            ("max", max.into_bound_py_any(py)?),
            ("low", low.into_bound_py_any(py)?),
            ("high", high.into_bound_py_any(py)?),
            ("index", index.into_bound_py_any(py)?),
            ("pattern", pattern.into_bound_py_any(py)?),
        ],
    )
}

/// The `DirMatch` member for `d`.
fn dir_match<'py>(py: Python<'py>, d: DirMatch) -> PyResult<Bound<'py, PyAny>> {
    static MEMBERS: PyOnceLock<Vec<Py<PyAny>>> = PyOnceLock::new();
    // The Python enum lists its members in the order of the Rust variants.
    let members = MEMBERS.get_or_try_init(py, || {
        let class = py.import("globstar")?.getattr("DirMatch")?;
        class.try_iter()?.map(|m| m.map(Bound::unbind)).collect()
    })?;
    Ok(members[d as usize].bind(py).clone())
}

/// A compiled glob, or a union of globs that matches when any member does.
#[pyclass(frozen, module = "globstar")]
pub struct Glob {
    inner: RGlob,
    /// The `str` given, or a tuple of the `str`s of the iterable given.
    patterns: Py<PyAny>,
    dot: bool,
    case_insensitive: bool,
}

#[pymethods]
impl Glob {
    #[new]
    #[pyo3(signature = (patterns, *, dot = true, case_insensitive = false))]
    fn new(
        py: Python<'_>,
        patterns: &Bound<'_, PyAny>,
        dot: bool,
        case_insensitive: bool,
    ) -> PyResult<Self> {
        let opts = CompileOptions::default()
            .dot(dot)
            .case_insensitive(case_insensitive);
        let strs = strs(patterns, "patterns")?;
        let members = texts(&strs)?;
        let (inner, patterns) = if patterns.is_instance_of::<PyString>() {
            (RGlob::new_with(members[0], opts), patterns.clone().unbind())
        } else {
            let tuple = PyTuple::new(py, &strs)?;
            (RGlob::union_with(&members, opts), tuple.into_any().unbind())
        };
        let inner = inner.map_err(|e| glob_error(py, &e, &members))?;
        Ok(Self {
            inner,
            patterns,
            dot,
            case_insensitive,
        })
    }

    /// The pattern as given, or a tuple of the union's patterns.
    #[getter]
    fn patterns(&self, py: Python<'_>) -> Py<PyAny> {
        self.patterns.clone_ref(py)
    }

    #[getter]
    fn dot(&self) -> bool {
        self.dot
    }

    #[getter]
    fn case_insensitive(&self) -> bool {
        self.case_insensitive
    }

    /// Whether `path` matches. Paths use `/` and are relative, like `src/a.rs`.
    fn is_match(&self, path: &str) -> bool {
        self.inner.is_match(path.as_bytes())
    }

    /// How the glob relates to the folder `path` and the paths below it.
    fn match_dir<'py>(
        &self,
        py: Python<'py>,
        path: &str,
    ) -> PyResult<Bound<'py, PyAny>> {
        dir_match(py, self.inner.match_dir(path.as_bytes()))
    }

    /// The literal folders every match starts in, like `["src/"]`.
    fn static_prefixes(&self) -> Vec<String> {
        self.inner
            .static_prefixes()
            .into_iter()
            .map(|p| {
                String::from_utf8(p).unwrap_or_else(|e| {
                    String::from_utf8_lossy(e.as_bytes()).into_owned()
                })
            })
            .collect()
    }

    /// The paths that match, in order, as the same objects.
    fn filter<'py>(
        &self,
        py: Python<'py>,
        paths: &Bound<'py, PyAny>,
    ) -> PyResult<Bound<'py, PyList>> {
        let out = PyList::empty(py);
        self.each(
            paths,
            |item, hit| if hit { out.append(item) } else { Ok(()) },
        )?;
        Ok(out)
    }

    /// How many of the paths match.
    fn count(&self, paths: &Bound<'_, PyAny>) -> PyResult<usize> {
        let mut n = 0;
        self.each(paths, |_, hit| {
            n += usize::from(hit);
            Ok(())
        })?;
        Ok(n)
    }

    /// How many records of `data` match. `data` holds paths split by `sep`.
    #[pyo3(
        signature = (data, *, sep = b"\0".as_slice(), threads = None),
        text_signature = "($self, /, data, *, sep=b'\\x00', threads=None)"
    )]
    fn count_bytes(
        &self,
        py: Python<'_>,
        data: &Bound<'_, PyAny>,
        sep: &[u8],
        threads: Option<NonZeroUsize>,
    ) -> PyResult<usize> {
        let sep = buffer::separator(sep)?;
        buffer::with_bytes(py, data, |buf| {
            buffer::count(&self.inner, buf, sep, threads)
        })
    }

    /// One byte per record of `data`: 1 when it matches, else 0.
    #[pyo3(
        signature = (data, *, sep = b"\0".as_slice(), threads = None),
        text_signature = "($self, /, data, *, sep=b'\\x00', threads=None)"
    )]
    fn mask_bytes<'py>(
        &self,
        py: Python<'py>,
        data: &Bound<'py, PyAny>,
        sep: &[u8],
        threads: Option<NonZeroUsize>,
    ) -> PyResult<Bound<'py, PyBytes>> {
        let sep = buffer::separator(sep)?;
        let mask = buffer::with_bytes(py, data, |buf| {
            buffer::mask(&self.inner, buf, sep, threads)
        })?;
        Ok(PyBytes::new(py, &mask))
    }

    fn __repr__(&self, py: Python<'_>) -> PyResult<String> {
        let mut out = format!("Glob({}", self.patterns.bind(py).repr()?);
        if !self.dot {
            out.push_str(", dot=False");
        }
        if self.case_insensitive {
            out.push_str(", case_insensitive=True");
        }
        out.push(')');
        Ok(out)
    }

    /// Pickles via `_rebuild`; PyPy fails `__getnewargs_ex__` on protocols 2-3.
    fn __reduce__<'py>(
        &self,
        py: Python<'py>,
    ) -> PyResult<(Bound<'py, PyAny>, Bound<'py, PyTuple>)> {
        let rebuild = py.import("globstar._globstar")?.getattr("_rebuild")?;
        let args = (self.patterns.bind(py), self.dot, self.case_insensitive)
            .into_pyobject(py)?;
        Ok((rebuild, args))
    }
}

impl Glob {
    /// Match every `str` of an iterable, handing each item and result to `f`.
    fn each<'py>(
        &self,
        paths: &Bound<'py, PyAny>,
        mut f: impl FnMut(&Bound<'py, PyAny>, bool) -> PyResult<()>,
    ) -> PyResult<()> {
        let mut one = |item: &Bound<'py, PyAny>| {
            let hit = self
                .inner
                .is_match(item.cast::<PyString>()?.to_str()?.as_bytes());
            f(item, hit)
        };
        // Reading a list without an iterator object is measurably faster.
        if let Ok(list) = paths.cast::<PyList>() {
            return list.iter().try_for_each(|item| one(&item));
        }
        paths.try_iter()?.try_for_each(|item| one(&item?))
    }
}

/// The text the walker compiled: `body` of `"{error} (read as '{body}')"`.
fn read_as<'a>(raw: &'a str, reason: &'a str) -> &'a str {
    reason
        .strip_suffix("')")
        .and_then(|r| r.split_once(" (read as '"))
        .map_or(raw, |(_, body)| body)
}

fn walk_error(py: Python<'_>, e: RWalkError) -> PyErr {
    try_walk_error(py, e).unwrap_or_else(|e| e)
}

fn try_walk_error(py: Python<'_>, e: RWalkError) -> PyResult<PyErr> {
    let message = e.to_string();
    let (kind, pattern, reason, path, cause) = match e {
        RWalkError::InvalidPattern {
            pattern,
            reason,
            source,
        } => {
            let read = [read_as(&pattern, &reason)];
            let cause = source.map(|s| glob_error(py, &s, &read));
            ("InvalidPattern", Some(pattern), Some(reason), None, cause)
        }
        RWalkError::Io { path, source } => {
            let cause = PyErr::from(source);
            let path = path.into_os_string();
            cause.value(py).setattr("filename", &path)?;
            ("Io", None, None, Some(path), Some(cause))
        }
        _ => ("Unknown", None, None, None, None),
    };
    let err = exception::<WalkError, _>(
        py,
        message,
        [
            ("kind", kind.into_bound_py_any(py)?),
            ("pattern", pattern.into_bound_py_any(py)?),
            ("reason", reason.into_bound_py_any(py)?),
            ("path", path.into_bound_py_any(py)?),
        ],
    )?;
    err.set_cause(py, cause);
    Ok(err)
}

/// The files under `cwd` that match `patterns`, like `@globstar/walk`'s `glob`.
#[pyfunction]
#[pyo3(signature = (
    patterns,
    *,
    cwd = None,
    dot = false,
    case_insensitive = false,
    follow_symlinks = true,
    absolute = false,
    ignore = None,
))]
#[allow(clippy::too_many_arguments)]
fn glob(
    py: Python<'_>,
    patterns: &Bound<'_, PyAny>,
    cwd: Option<PathBuf>,
    dot: bool,
    case_insensitive: bool,
    follow_symlinks: bool,
    absolute: bool,
    ignore: Option<&Bound<'_, PyAny>>,
) -> PyResult<Vec<OsString>> {
    let patterns = strs(patterns, "patterns")?;
    let members = texts(&patterns)?;
    let ignore = ignore.map(|i| strs(i, "ignore")).transpose()?;
    let ignore = texts(&ignore.unwrap_or_default())?
        .into_iter()
        .map(str::to_owned)
        .collect();
    // GraalPy on Windows keeps a working directory of its own.
    #[cfg(all(GraalPy, windows))]
    let cwd = match cwd {
        Some(cwd) => cwd,
        None => py.import("os")?.call_method0("getcwd")?.extract()?,
    };
    #[cfg(not(all(GraalPy, windows)))]
    let cwd = cwd.unwrap_or_else(|| PathBuf::from("."));
    let opts = WalkOptions {
        cwd,
        dot,
        case_insensitive,
        follow_symlinks,
        ignore,
    };
    py.detach(|| -> Result<Vec<OsString>, RWalkError> {
        Walk::from_patterns(&members, opts)?
            .map(|entry| {
                let e = entry?;
                Ok(if absolute {
                    e.into_path().into_os_string()
                } else {
                    e.relative().into_owned().into()
                })
            })
            .collect()
    })
    .map_err(|e| walk_error(py, e))
}

/// A `Glob` from its pickled state; see `Glob.__reduce__`.
#[pyfunction]
fn _rebuild(
    py: Python<'_>,
    patterns: &Bound<'_, PyAny>,
    dot: bool,
    case_insensitive: bool,
) -> PyResult<Glob> {
    Glob::new(py, patterns, dot, case_insensitive)
}

/// Escape the glob syntax in `text`, so the pattern matches only `text`.
#[pyfunction]
fn escape(text: &str) -> Cow<'_, str> {
    globstar::escape(text)
}

/// `(negated, prefix, rest)` of `pattern`, which Python wraps in a `Split`.
#[pyfunction]
fn split_prefix<'a>(
    py: Python<'_>,
    pattern: &'a str,
) -> PyResult<(bool, Cow<'a, str>, Cow<'a, str>)> {
    let s = globstar::split_prefix(pattern)
        .map_err(|e| glob_error(py, &e, &[pattern]))?;
    Ok((s.negated, s.prefix, s.rest))
}

#[pymodule]
fn _globstar(m: &Bound<'_, PyModule>) -> PyResult<()> {
    let py = m.py();
    m.add_class::<Glob>()?;
    m.add("GlobError", py.get_type::<GlobError>())?;
    m.add("WalkError", py.get_type::<WalkError>())?;
    m.add_function(wrap_pyfunction!(glob, m)?)?;
    m.add_function(wrap_pyfunction!(escape, m)?)?;
    m.add_function(wrap_pyfunction!(split_prefix, m)?)?;
    m.add_function(wrap_pyfunction!(_rebuild, m)?)?;
    m.add("MAX_PATTERN_LEN", MAX_PATTERN_LEN)?;
    m.add("MAX_BRACE_NESTING", MAX_BRACE_NESTING)?;
    Ok(())
}
