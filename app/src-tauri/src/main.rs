#![cfg_attr(not(debug_assertions), windows_subsystem = "windows")]

//! The desktop shell. It starts the Python engine, passes JSON-RPC lines
//! between it and the window, and lets the window play the opened audio.

use std::env::consts::EXE_SUFFIX;
use std::io::{BufRead, BufReader, Write};
use std::path::PathBuf;
use std::process::{Child, ChildStdin, Command, Stdio};
use std::sync::Mutex;

use tauri::{AppHandle, Emitter, Manager, RunEvent, State};

#[derive(Default)]
struct Engine(Mutex<Option<(Child, ChildStdin)>>);

/// A bundled engine if there is one, otherwise the project's own Python.
fn engine_path(app: &AppHandle) -> PathBuf {
    if let Some(path) = std::env::var_os("DRUM2MIDI_ENGINE") {
        return path.into();
    }
    if let Ok(resources) = app.path().resource_dir() {
        let bundled = resources.join("engine").join(format!("drum2midi-sidecar{EXE_SUFFIX}"));
        if bundled.is_file() {
            return bundled;
        }
    }
    let scripts = if cfg!(windows) { "Scripts" } else { "bin" };
    PathBuf::from(env!("CARGO_MANIFEST_DIR"))
        .join("../../.venv")
        .join(scripts)
        .join(format!("drum2midi-sidecar{EXE_SUFFIX}"))
}

fn start(app: &AppHandle) -> Result<(Child, ChildStdin), String> {
    let path = engine_path(app);
    let mut command = Command::new(&path);
    command.stdin(Stdio::piped()).stdout(Stdio::piped());
    #[cfg(windows)]
    {
        use std::os::windows::process::CommandExt;
        const CREATE_NO_WINDOW: u32 = 0x0800_0000;
        command.stderr(Stdio::null()).creation_flags(CREATE_NO_WINDOW);
    }
    let mut child = command
        .spawn()
        .map_err(|e| format!("Can't start the engine at {}: {e}", path.display()))?;
    let stdin = child.stdin.take().ok_or("The engine has no input")?;
    let stdout = child.stdout.take().ok_or("The engine has no output")?;
    let app = app.clone();
    std::thread::spawn(move || {
        for line in BufReader::new(stdout).lines().map_while(Result::ok) {
            let _ = app.emit("engine-message", line);
        }
        let _ = app.emit("engine-stopped", ());
    });
    Ok((child, stdin))
}

/// Async so a full pipe can't freeze the window.
#[tauri::command(async)]
fn engine_send(app: AppHandle, engine: State<'_, Engine>, line: String) -> Result<(), String> {
    let mut slot = engine.0.lock().map_err(|e| e.to_string())?;
    if let Some((child, _)) = slot.as_mut() {
        if !matches!(child.try_wait(), Ok(None)) {
            *slot = None;
        }
    }
    if slot.is_none() {
        *slot = Some(start(&app)?);
    }
    let (_, stdin) = slot.as_mut().ok_or("The engine is not running")?;
    writeln!(stdin, "{line}").and_then(|_| stdin.flush()).map_err(|e| e.to_string())
}

/// Let the window play one audio file; nothing else on disk is readable.
#[tauri::command]
fn allow_audio(app: AppHandle, path: PathBuf) -> Result<(), String> {
    const AUDIO: [&str; 7] = ["wav", "mp3", "aif", "aiff", "flac", "m4a", "ogg"];
    let kind = path.extension().and_then(|e| e.to_str()).unwrap_or("").to_lowercase();
    if !AUDIO.contains(&kind.as_str()) {
        return Err("That is not an audio file".into());
    }
    app.asset_protocol_scope().allow_file(&path).map_err(|e| e.to_string())
}

fn main() {
    tauri::Builder::default()
        .plugin(tauri_plugin_dialog::init())
        .plugin(tauri_plugin_opener::init())
        .manage(Engine::default())
        .invoke_handler(tauri::generate_handler![engine_send, allow_audio])
        .build(tauri::generate_context!())
        .expect("the app could not start")
        .run(|app, event| {
            if let RunEvent::Exit = event {
                if let Ok(mut slot) = app.state::<Engine>().0.lock() {
                    if let Some((mut child, stdin)) = slot.take() {
                        // Closing its input makes the engine stop its workers and exit.
                        drop(stdin);
                        let _ = child.wait();
                    }
                }
            }
        });
}
