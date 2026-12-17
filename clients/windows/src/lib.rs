//! Freefall client for Windows.
//!
//! The session, protocol, safety and privacy rules come from
//! `freefall-client-core`. This crate adds the Windows backends:
//!
//! - capture: Windows.Graphics.Capture. Full screen (the default): one
//!   monitor item. Private mode (opt-in): one item per top-level window of
//!   the bound process (pid plus creation time), composited on black; no
//!   window, no frame ([`frame`], [`winlist`], `win::capture`).
//! - accessibility: UI Automation, one cache request on the target's own
//!   windows; password fields are never read ([`uia`], `win::ax`).
//! - input: UIA patterns (Invoke, Toggle, Select, Value, SetFocus) for
//!   element lines and posted window messages for raw lines in background
//!   mode, never moving the pointer ([`background`]); SendInput tagged with
//!   EVENT_TAG only in drive mode, refused while a modifier is held ([`keys`]).
//! - user monitor: low-level keyboard and mouse hooks; Esc twice stops
//!   everything, user input takes over ([`hooks`], `win::monitor`).
//!
//! Everything that decides something is OS-neutral and tested on any OS.
//! The `win` module only calls the Windows APIs and is compiled on Windows
//! (checked from a Mac with `make check-windows`).

pub mod background;
pub mod brain;
pub mod frame;
pub mod hooks;
pub mod keys;
pub mod uia;
pub mod winlist;

#[cfg(windows)]
pub mod win;

use freefall_client_core::fakes;
use freefall_client_core::runner::{self, Args, FAKE_TARGET, RunHooks};
use freefall_client_core::transport::OwnerProof;

pub const CLIENT_NAME: &str = concat!(
    "freefall-windows/",
    env!("CARGO_PKG_VERSION_MAJOR"),
    ".",
    env!("CARGO_PKG_VERSION_MINOR")
);

/// Shown before the first frame: what is shared, with whom, and how to stop.
pub fn disclosure(a: &Args) -> String {
    let what = match &a.private {
        Some(name) => format!("only the windows of {name} (Private mode)"),
        None => "your full screen (display 1)".into(),
    };
    format!(
        "Freefall is sharing {what} with the brain at {} until this run ends. \
         Windows draws a yellow border around what is shared. Press Esc twice to stop everything. \
         Esc twice may not reach Freefall while a window running as administrator has focus; \
         click another window first, or close this terminal to stop.",
        a.brain
    )
}

// A leading switch keeps launch local to Windows and out of model-controlled text.
fn parse_windows(args: &[String]) -> Result<(Args, Option<&'static str>), String> {
    let launch = args.first().is_some_and(|s| s == "--launch");
    let args = if launch { &args[1..] } else { args };
    let a = runner::parse_args(args)
        .map_err(|e| format!("{e}\nWindows: --launch --mode background --private notepad|mspaint"))?;
    if !launch {
        return Ok((a, None));
    }
    if a.fake || a.mode != freefall_client_core::protocol::Mode::Background {
        return Err("--launch requires a real background session".into());
    }
    let exe = launch_executable(a.private.as_deref().unwrap_or_default())?;
    Ok((a, Some(exe)))
}

fn launch_executable(name: &str) -> Result<&'static str, String> {
    let exe = match name.to_ascii_lowercase().as_str() {
        "notepad" | "notepad.exe" => "notepad.exe",
        "mspaint" | "mspaint.exe" => "mspaint.exe",
        _ => return Err("bad_command: unsupported Windows app".into()),
    };
    Ok(exe)
}

/// The binary: `--fake` runs the fake backends on any OS; otherwise the real
/// Windows backends (Windows only).
pub fn main() -> i32 {
    let args: Vec<String> = std::env::args().skip(1).collect();
    let owned = args.first().is_some_and(|x| x == "--owned");
    let args = if owned { &args[1..] } else { &args[..] };
    let act = owned && args.first().is_some_and(|x| x == "--act");
    let (mut a, launch) = match parse_windows(if act { &args[1..] } else { args }) {
        Ok(a) => a,
        Err(e) => {
            eprintln!("{e}");
            return 2;
        }
    };
    let owner = if owned {
        match OwnerProof::read() {
            Ok(proof) => Some(proof),
            Err(e) => return runner::exit_code(Err(e)),
        }
    } else {
        None
    };
    if act {
        if a.text.is_none() || a.mode != freefall_client_core::protocol::Mode::DryRun || launch.is_some() {
            return runner::exit_code(Err("Act requires a task and no other mode".into()));
        }
        a.mode = freefall_client_core::protocol::Mode::Drive;
    }
    let print = |line: String| println!("{line}");
    let result = if a.fake {
        // --fake never starts a brain: it is the Start menu entry's check
        // for one that already answers.
        let backends = fakes::backends(a.private.as_ref().map(|_| FAKE_TARGET)).0;
        runner::run_owned(CLIENT_NAME, &a, backends, RunHooks::fake(), print, owner).map_err(explain)
    } else if owned {
        eprintln!("{}", disclosure(&a));
        real(&a, launch, print, owner)
    } else {
        run_real(&a, launch, print)
    };
    runner::exit_code(result)
}

/// A real run, with the bundled brain started first when none listens
/// (public #1213), before anything is shared.
fn run_real(a: &Args, launch: Option<&str>, print: impl FnMut(String)) -> Result<(), String> {
    let exe = std::env::current_exe().unwrap_or_default();
    let mut started = brain::ensure(&a.brain, &exe, brain::START_WAIT)?;
    if let Some(b) = &started {
        for note in b.notes() {
            eprintln!("brain: {note}");
        }
    }
    eprintln!("{}", disclosure(a));
    let result = real(a, launch, print, None);
    match &mut started {
        // The brain this run started: if it died, its own output says why.
        Some(b) => result.map_err(|e| match b.exited() {
            Some(why) => format!("{e}\n{why}"),
            None => e,
        }),
        None => result.map_err(explain),
    }
}

/// "cannot reach the brain" alone does not say what to do: add how to start
/// one. Only for a brain this run did not start.
pub fn explain(error: String) -> String {
    if error.starts_with("cannot reach the brain:") {
        format!("{error}\n{}", brain::START_HINT)
    } else {
        error
    }
}

#[cfg(windows)]
fn real(a: &Args, launch: Option<&str>, output: impl FnMut(String), owner: Option<OwnerProof>) -> Result<(), String> {
    win::init()?;
    let target = match launch {
        Some(exe) => Some(win::launch(exe)?),
        None => a.private.as_deref().map(win::find_target).transpose()?,
    };
    let backends = win::backends(target, a.mode == freefall_client_core::protocol::Mode::Background)?;
    let monitor = win::monitor::Monitor::start()?;
    let hooks = RunHooks {
        // Unused without --private (full screen binds nothing).
        target: target.unwrap_or(FAKE_TARGET),
        // The session owns the monitor; the hooks come off when it ends.
        user_events: Box::new(move || monitor.drain()),
    };
    runner::run_owned(CLIENT_NAME, a, backends, hooks, output, owner)
}

#[cfg(not(windows))]
fn real(_: &Args, _: Option<&str>, _: impl FnMut(String), _: Option<OwnerProof>) -> Result<(), String> {
    let _ = RunHooks {
        target: FAKE_TARGET,
        user_events: Box::new(Vec::new),
    };
    Err("the real Windows backends run on Windows only; use --fake here".into())
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn model_launch_accepts_only_bare_app_names() {
        assert_eq!(launch_executable("NOTEPAD").unwrap(), "notepad.exe");
        assert_eq!(launch_executable("mspaint.exe").unwrap(), "mspaint.exe");
        for name in [
            r"C:\notepad.exe",
            "notepad file",
            "notepad.exe.exe",
            "cmd",
            "https://example.org",
        ] {
            assert!(launch_executable(name).is_err());
        }
    }

    #[test]
    fn launch_requires_explicit_live_scope() {
        let parse = |s: &str| parse_windows(&s.split_whitespace().map(String::from).collect::<Vec<_>>());
        assert_eq!(
            parse("--launch --mode background --private NotePad.exe").unwrap().1,
            Some("notepad.exe")
        );
        assert_eq!(parse("--text --launch").unwrap().1, None);
        for args in [
            "--launch --private notepad",
            "--launch --mode background --private notepad --fake",
            "--launch --mode background --private ../notepad.exe",
            "--launch --mode background --private cmd",
            "--launch --mode background",
        ] {
            assert!(parse(args).is_err(), "{args}");
        }
    }

    #[test]
    fn client_name_reports_the_package_release() {
        let release = CLIENT_NAME.strip_prefix("freefall-windows/").unwrap();
        assert!(release.split('.').eq(env!("CARGO_PKG_VERSION").split('.').take(2)));
    }

    #[test]
    fn the_disclosure_names_what_is_shared() {
        let full = runner::parse_args(&["--fake".to_string()]).unwrap();
        assert!(disclosure(&full).contains("full screen"));
        assert!(disclosure(&full).contains("Esc twice"));
        assert!(
            disclosure(&full).contains("running as administrator has focus"),
            "the hooks' known gap is said"
        );
        let private = runner::parse_args(&["--private".to_string(), "notepad".to_string()]).unwrap();
        assert!(disclosure(&private).contains("only the windows of notepad"));
    }

    #[test]
    fn a_refused_brain_says_how_to_start_one() {
        let refused = "cannot reach the brain: connection refused (os error 10061)".to_string();
        let explained = explain(refused.clone());
        assert!(explained.starts_with(&refused));
        assert!(explained.contains("freefall-brain.cmd"), "{explained}");
        assert!(explained.contains("--port"), "{explained}");
        let other = "handshake failed: bad response".to_string();
        assert_eq!(explain(other.clone()), other);
    }

    #[test]
    fn real_backends_say_where_they_run() {
        #[cfg(not(windows))]
        assert!(
            real(&runner::parse_args(&[]).unwrap(), None, |_| {}, None)
                .unwrap_err()
                .contains("Windows only")
        );
    }
}
