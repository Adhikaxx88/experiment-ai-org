#![forbid(unsafe_code)]
use std::{env, fs::File, io::Read, process::ExitCode};

fn main() -> ExitCode {
    let mut args = env::args_os().skip(1);
    let file = match (args.next().as_deref(), args.next(), args.next()) {
        (Some(command), None, None) if command == "--version" => {
            println!("nusa {}", env!("CARGO_PKG_VERSION"));
            return ExitCode::SUCCESS;
        }
        (Some(command), Some(file), None) if command == "check" => file,
        _ => {
            eprintln!("usage: nusa check <plan.json> | nusa --version");
            return ExitCode::from(2);
        }
    };
    let mut input = Vec::new();
    if File::open(file)
        .and_then(|f| f.take(nusa::MAX_BYTES as u64 + 1).read_to_end(&mut input))
        .is_err()
    {
        eprintln!("input_unreadable");
        return ExitCode::from(2);
    }
    match nusa::check(&input) {
        Ok(count) => {
            println!("valid tasks={count}");
            ExitCode::SUCCESS
        }
        Err(code) => {
            eprintln!("{code}");
            ExitCode::FAILURE
        }
    }
}
