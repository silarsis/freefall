//! The real Windows backends. Compiled on Windows only; every decision they
//! make lives in the OS-neutral modules next to this one, tested on any OS.

pub mod ax;
pub mod capture;
pub mod input;
pub mod jpeg;
pub mod monitor;
pub mod probe;

use freefall_client_core::backend::Backends;
use freefall_client_core::privacy::TargetBinding;
use windows::Win32::System::Com::{COINIT_MULTITHREADED, CoInitializeEx};
use windows::Win32::UI::HiDpi::{DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2, SetProcessDpiAwarenessContext};

use crate::winlist;

/// Once per process, on the thread that runs the session: per-monitor DPI
/// awareness (every coordinate is a physical pixel) and a COM apartment.
pub fn init() -> Result<(), String> {
    // SAFETY: process-wide settings, called before any window or COM object.
    unsafe {
        // Fails when already set (by a manifest): fine either way.
        let _ = SetProcessDpiAwarenessContext(DPI_AWARENESS_CONTEXT_PER_MONITOR_AWARE_V2);
        let hr = CoInitializeEx(None, COINIT_MULTITHREADED);
        if hr.is_err() {
            return Err(format!("COM: {}", windows::core::Error::from(hr)));
        }
    }
    Ok(())
}

/// The app instance for `--private NAME`: the process of the topmost visible
/// window whose executable is NAME.exe.
pub fn find_target(name: &str) -> Result<TargetBinding, String> {
    winlist::find_target(&probe::windows(), name, &probe::image_path)
}

/// Capture, UI Automation, input and the process probe. `target` is the
/// bound instance in Private mode; None for full screen.
pub fn backends(target: Option<TargetBinding>, background: bool) -> Result<Backends, String> {
    let input = input::WinInput::default();
    Ok(Backends {
        capture: Box::new(capture::WinCapture::new(target)?),
        ax: Box::new(ax::WinAx::new(background, input.launched.clone())?),
        input: Box::new(input),
        probe: Box::new(probe::WinProbe),
    })
}

/// Packaged apps may hand off to another PID. Wait for a visible app window
/// and check the image before binding, even when an instance already exists.
pub(crate) fn launch(exe: &str) -> Result<TargetBinding, String> {
    use std::time::{Duration, Instant};
    use windows::Win32::System::SystemInformation::GetSystemDirectoryW;

    let mut buf = [0u16; 512];
    // SAFETY: the API receives the size of the writable slice.
    let len = unsafe { GetSystemDirectoryW(Some(&mut buf)) } as usize;
    if len == 0 || len >= buf.len() {
        return Err("cannot locate Windows system directory".into());
    }
    let path = std::path::PathBuf::from(String::from_utf16_lossy(&buf[..len])).join(exe);
    let mut child = std::process::Command::new(&path)
        .spawn()
        .map_err(|e| format!("launch {exe}: {e}"))?;
    let deadline = Instant::now() + Duration::from_secs(12);
    let mut ready = None;
    while Instant::now() < deadline {
        std::thread::sleep(Duration::from_millis(100));
        if let Some(status) = child.try_wait().map_err(|e| e.to_string())?
            && !status.success()
        {
            return Err(format!("{exe} exited with {status}"));
        }
        let target = find_target(exe).ok().filter(|t| {
            let image = probe::image_path(t.pid).unwrap_or_default().to_ascii_lowercase();
            image == path.to_string_lossy().to_ascii_lowercase()
                || image.starts_with(r"c:\program files\windowsapps\microsoft.")
                    && (image.contains(r"\microsoft.windowsnotepad_") || image.contains(r"\microsoft.paint_"))
        });
        if let Some(t) = target {
            let (prev, since) = *ready.get_or_insert((t, Instant::now()));
            if prev == t && since.elapsed() >= Duration::from_secs(1) {
                return Ok(t);
            }
            if prev == t {
                continue;
            }
        }
        ready = None;
    }
    Err(format!("no trusted visible window for {exe} after launch"))
}
