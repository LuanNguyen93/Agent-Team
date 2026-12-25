//! Class `runner-unbounded`: jest and vitest calls without a worker cap.
mod common;
use common::*;
use serde_json::{json, Value};
use std::fs;

const PRE: &str = "PreToolUse";

fn package(e: &Env, dir: &str, test_script: &str) {
    let dir = e.proj.join(dir);
    fs::create_dir_all(&dir).unwrap();
    let body = json!({"scripts": {"test": test_script}}).to_string();
    fs::write(dir.join("package.json"), body).unwrap();
}

fn blocked(e: &Env, cmd: &str) -> String {
    let out = e.run(PRE, &bash(cmd));
    assert_eq!(out.code, 2, "should block: {cmd}");
    assert!(out.stderr.contains("runner-unbounded"), "{}", out.stderr);
    out.stderr
}

fn passes(e: &Env, cmd: &str) {
    let out = e.run(PRE, &bash(cmd));
    assert!(out.silent(), "should pass: {cmd}: {}", out.stderr);
}

#[test]
fn a_runner_without_a_worker_cap_is_blocked_with_the_flag_to_add() {
    let e = Env::new();
    for (cmd, runner) in [
        ("npx jest", "jest"),
        ("vitest run", "vitest"),
        ("pnpm exec vitest run", "vitest"),
        ("yarn jest src", "jest"),
        ("bunx vitest@3 run", "vitest"),
        ("node node_modules/jest/bin/jest.js", "jest"),
        ("CI=1 ./node_modules/.bin/jest", "jest"),
        ("timeout 600 npx jest 2>&1 | tail -5", "jest"),
        ("npx jest && npx jest --maxWorkers=2", "jest"),
        ("vitest -w", "vitest"),
        ("npx jest -- src/a", "jest"),
    ] {
        let said = blocked(&e, cmd);
        let add = format!("to the {runner} call");
        assert!(said.contains("Add `--maxWorkers="), "{cmd}: {said}");
        assert!(said.contains(&add), "{cmd}: {said}");
    }
}

#[test]
fn a_capped_or_informational_call_passes() {
    let e = Env::new();
    for cmd in [
        "npx jest --maxWorkers=2",
        "jest --runInBand",
        "jest -i",
        "jest -w 2",
        "npx vitest run --maxWorkers=4",
        "vitest run --no-file-parallelism",
        "vitest run --fileParallelism=false",
        "vitest run --poolOptions.forks.singleFork",
        "VITEST_MAX_FORKS=2 npx vitest run",
        "npx jest --version",
    ] {
        passes(&e, cmd);
    }
}

#[test]
fn a_runner_name_that_is_not_invoked_passes() {
    let e = Env::new();
    for cmd in [
        "echo jest",
        "grep -r vitest src",
        "cat jest.config.js",
        "npm install -D jest",
        "pnpm add -D vitest",
        "git commit -m \"run npx jest in CI\"",
        "cat > n.md <<EOF\nnpx jest\nEOF",
    ] {
        passes(&e, cmd);
    }
}

#[test]
fn a_test_script_counts_only_when_it_names_a_runner() {
    let e = Env::new();
    passes(&e, "npm test"); // no package.json
    package(&e, "", "node x.js");
    passes(&e, "npm test");
    package(&e, "", "jest --maxWorkers=2");
    passes(&e, "npm test");
    package(&e, "", "jest");
    for (cmd, rerun) in [
        ("npm test", "npm test -- --maxWorkers="),
        ("npm t", "npm test -- --maxWorkers="),
        ("npm run test -- --ci", "npm test -- --maxWorkers="),
        // Yarn and pnpm can pass a `--` on to the runner, so none is added.
        ("yarn test", "yarn test --maxWorkers="),
        ("pnpm test", "pnpm run test --maxWorkers="),
    ] {
        let said = blocked(&e, cmd);
        assert!(said.contains(rerun), "{cmd}: {said}");
    }
    passes(&e, "npm test -- --maxWorkers=2");
    passes(&e, "npm test --workspaces");
}

#[test]
fn the_package_is_found_where_the_command_runs() {
    let e = Env::new();
    package(&e, "web", "vitest run");
    passes(&e, "npm test");
    for cmd in [
        "cd web && npm test",
        "npm --prefix web test",
        "npm test --prefix web",
        "pnpm -C web test",
        "(cd web; npm test)",
    ] {
        blocked(&e, cmd);
    }
    passes(&e, "cd \"$DIR\" && npm test");
    passes(&e, "(cd web); npm test");
    let mut from_web = bash("npm test");
    from_web["cwd"] = json!(e.proj.join("web"));
    assert_eq!(e.run(PRE, &from_web).code, 2);
}

#[test]
fn a_cap_in_the_config_passes() {
    for (file, body, cmd) in [
        (
            "jest.config.js",
            "module.exports = {maxWorkers: 2}",
            "npm test",
        ),
        (
            "vitest.config.ts",
            "export default {test: {maxWorkers: 2}}",
            "vitest run",
        ),
        (
            "vite.config.mjs",
            "export default {test: {fileParallelism: false}}",
            "npx vitest",
        ),
        (
            "package.json",
            r#"{"scripts":{"test":"jest"},"jest":{"maxWorkers":1}}"#,
            "npm test",
        ),
        (
            "vitest.config.cjs",
            "module.exports = {test: {maxWorkers: 2}}",
            "vitest run",
        ),
        (
            "vitest.config.cts",
            "export default {test: {maxWorkers: 2}}",
            "vitest run",
        ),
        (
            "vite.config.cjs",
            "module.exports = {test: {maxWorkers: 2}}",
            "vitest run",
        ),
        (
            "vite.config.cts",
            "export default {test: {maxWorkers: 2}}",
            "vitest run",
        ),
        (
            "ci.config.js",
            "module.exports = {maxWorkers: 2}",
            "npx jest -c ci.config.js",
        ),
    ] {
        let e = Env::new();
        package(&e, "", "jest");
        blocked(&e, cmd);
        fs::write(e.proj.join(file), body).unwrap();
        passes(&e, cmd);
    }
}

#[test]
fn powershell_calls_are_judged_too() {
    let e = Env::new();
    let ps = |cmd: &str| json!({"tool_name": "PowerShell", "tool_input": {"command": cmd}});
    for cmd in ["npx vitest run", r".\node_modules\.bin\jest.cmd"] {
        assert_eq!(e.run(PRE, &ps(cmd)).code, 2, "{cmd}");
    }
    assert!(e
        .run(PRE, &ps("npx vitest run `\n  --maxWorkers=2"))
        .silent());
}

#[test]
fn the_worker_number_is_configurable_and_zero_turns_the_guard_off() {
    let e = Env::new();
    let with = |n: &str| e.run_env(PRE, &bash("npx jest"), &[("AGENT_TEAM_TEST_WORKERS", n)]);
    assert!(with("0").silent());
    assert!(with("7").stderr.contains("--maxWorkers=7"));
    let off = [("AGENT_TEAM_SKIP_CONTEXT_GUARD", "1")];
    assert_eq!(e.run_env(PRE, &bash("npx jest"), &off).code, 2);
    // Default: a quarter of the cores, at least 2 and at most 4.
    let cores = std::thread::available_parallelism().map_or(1, |n| n.get());
    let said = blocked(&e, "npx jest");
    let default = format!("--maxWorkers={}", (cores / 4).clamp(2, 4));
    assert!(said.contains(&default), "{said}");
    assert!(said.contains("All tests still run"), "{said}");
}

const CONFIG_ADVICE: &str = "`maxWorkers` in the jest/vitest config";

#[test]
fn a_flag_is_not_suggested_for_a_script_that_would_hand_it_to_another_command() {
    let e = Env::new();
    for script in [
        "jest && eslint .",
        "jest | tee out.log",
        "jest --maxWorkers=2 && jest -c e2e.js",
        "(jest)",
    ] {
        package(&e, "", script);
        for cmd in ["npm test", "npm test -- --maxWorkers=4"] {
            let said = blocked(&e, cmd);
            assert!(said.contains(CONFIG_ADVICE), "{script}: {said}");
            assert!(said.contains("inside the `test` script"), "{said}");
            assert!(said.contains("npx jest --maxWorkers="), "{said}");
            assert!(!said.contains("npm test -- --maxWorkers"), "{said}");
        }
    }
    package(&e, "", "jest --maxWorkers=2 && eslint .");
    passes(&e, "npm test");
    package(&e, "", "jest && eslint .");
    fs::write(e.proj.join("jest.config.js"), "({maxWorkers: 2})").unwrap();
    passes(&e, "npm test");
}

#[test]
fn a_flag_appended_to_a_script_that_ends_with_the_runner_caps_it() {
    let e = Env::new();
    for script in ["eslint . && jest", "cross-env CI=1 jest"] {
        package(&e, "", script);
        let said = blocked(&e, "npm test");
        assert!(said.contains("npm test -- --maxWorkers="), "{said}");
        passes(&e, "npm test -- --maxWorkers=4");
    }
}

#[test]
fn a_script_that_only_mentions_a_runner_in_a_word_passes() {
    let e = Env::new();
    for script in ["node test/jest-compat.js", "mocha -r jest-extended"] {
        package(&e, "", script);
        passes(&e, "npm test");
    }
}

#[test]
fn the_advice_never_retypes_the_users_command() {
    let e = Env::new();
    fs::create_dir_all(e.proj.join("web")).unwrap();
    let said = blocked(&e, "cd web && CI=1 npx jest -t 'a|b' | tail -5");
    assert!(
        said.contains("keep the rest of the command unchanged"),
        "{said}"
    );
    for retyped in ["a|b", "tail", "cd web", "CI=1", "-t "] {
        assert!(!said.contains(retyped), "{retyped}: {said}");
    }
}

#[test]
fn npm_exec_needs_the_cap_after_the_separator() {
    let e = Env::new();
    for cmd in ["npm exec jest", "npm exec jest --maxWorkers=3"] {
        let said = blocked(&e, cmd);
        assert!(said.contains("after a `--`"), "{cmd}: {said}");
        assert!(said.contains("npx jest --maxWorkers="), "{cmd}: {said}");
    }
    passes(&e, "npm exec -- jest --maxWorkers=3");
    passes(&e, "npm exec jest -- --maxWorkers=3");
}

#[test]
fn case_patterns_and_array_literals_are_not_calls() {
    let e = Env::new();
    for cmd in [
        "case $t in\n  jest) echo a ;;\n  vitest|jest) echo b ;;\nesac",
        "case \"$1\" in jest) echo a ;; vitest) echo b ;; esac",
        "tools=(jest vitest)",
        "tools=(\n  jest\n  vitest\n)",
    ] {
        passes(&e, cmd);
    }
    blocked(&e, "case $t in\n  a) npx jest ;;\nesac");
    blocked(&e, "x=$(npx jest)");
}

#[test]
fn a_package_json_with_a_byte_order_mark_is_read() {
    let e = Env::new();
    let body = "\u{feff}{\"scripts\":{\"test\":\"jest\"}}";
    fs::write(e.proj.join("package.json"), body).unwrap();
    blocked(&e, "npm test");
}

#[test]
fn a_folder_that_cannot_be_resolved_is_not_judged_by_another_package() {
    let e = Env::new();
    package(&e, "", "jest");
    passes(&e, r#"cd "D:\x\web" && npm test"#);
}

#[test]
fn a_package_above_the_repository_is_not_read() {
    let e = Env::new();
    package(&e, "..", "jest");
    passes(&e, "npm test");
}

#[test]
fn a_cap_in_the_config_of_the_starting_folder_passes() {
    let e = Env::new();
    package(&e, "web", "jest");
    blocked(&e, "cd web && npm test");
    fs::write(e.proj.join("jest.config.js"), "({maxWorkers: 2})").unwrap();
    passes(&e, "cd web && npm test");
}

#[cfg(unix)]
#[test]
fn a_config_that_is_not_a_regular_file_is_not_read() {
    let e = Env::new();
    // `/dev/null` stands in for `/dev/zero`, which would never end.
    passes(&e, "npx jest --config /dev/null");
}

#[test]
fn powershell_directory_changes_are_followed() {
    let e = Env::new();
    package(&e, "web", "jest");
    let ps = |cmd: &str| json!({"tool_name": "PowerShell", "tool_input": {"command": cmd}});
    for cmd in [
        "Push-Location web; npm test",
        "Set-Location web; npm test",
        "set-location -Path .\\web; npm test",
        "cd web; npm test",
    ] {
        assert_eq!(e.run(PRE, &ps(cmd)).code, 2, "{cmd}");
    }
    package(&e, "", "jest");
    for cmd in [
        "Push-Location $d; npm test",
        "Push-Location web; Pop-Location; npm test",
        "Set-Location (Join-Path $r web); npm test",
    ] {
        assert!(e.run(PRE, &ps(cmd)).silent(), "{cmd}");
    }
}

/// The command a refusal offers: its first indented line.
fn offered(said: &str) -> &str {
    said.lines().find_map(|l| l.strip_prefix("  ")).unwrap()
}

#[test]
fn the_offered_command_is_never_blocked_again() {
    for (script, cmd) in [
        ("jest", "npx jest"),
        ("jest", "vitest run"),
        ("jest", "npm exec jest"),
        ("jest", "npm test"),
        ("jest", "pnpm test"),
        ("jest", "yarn test"),
        ("vitest run", "npm t"),
        ("jest && eslint .", "npm test"),
        ("jest", "npm test --maxWorkers=2"),
        ("jest", "npm run test --runInBand"),
        ("jest", "vitest run --pool=forks"),
        ("jest 2>&1", "npm test"),
        ("vitest run 2>&1", "npm test"),
        ("jest &> log.txt", "npm test"),
    ] {
        let e = Env::new();
        package(&e, "", script);
        let said = blocked(&e, cmd);
        passes(&e, offered(&said));
    }
}

#[test]
fn a_redirection_at_the_end_of_a_script_still_takes_the_appended_cap() {
    let e = Env::new();
    for script in [
        "jest 2>&1",
        "vitest run 2>&1",
        "jest &> log.txt",
        "jest &>> log.txt",
        "jest >out.log",
        "jest 2> \"err log.txt\"",
        "jest >&2",
        "jest >> all.log 1>&2",
    ] {
        package(&e, "", script);
        let said = blocked(&e, "npm test");
        assert!(
            said.contains("npm test -- --maxWorkers="),
            "{script}: {said}"
        );
        passes(&e, "npm test -- --maxWorkers=2");
    }
}

#[test]
fn a_redirection_does_not_cut_the_cap_off_the_call() {
    let e = Env::new();
    for cmd in [
        "npx jest &> log.txt --maxWorkers=2",
        "npx jest 2>&1 --maxWorkers=2",
        "jest >& log.txt --runInBand",
        "npx jest -t 'a>' --maxWorkers=2",
        "# don't pipe >\nnpx jest --maxWorkers=2",
    ] {
        passes(&e, cmd);
    }
    for cmd in [
        "npx jest &> log.txt",
        "echo 'x >' && npx jest",
        "echo \"a\\\" >\" && npx jest",
        "# don't\nnpx jest 2>&1",
        "ls 2>&1 & npx jest",
        "ls >x;npx jest",
        "ls 2>/dev/null|npx jest",
    ] {
        blocked(&e, cmd);
    }
}

#[test]
fn a_comment_a_pipe_or_a_background_job_still_swallows_an_appended_flag() {
    let e = Env::new();
    for script in [
        "jest --ci # note",
        "jest &",
        "jest 2>&1 &",
        "jest & > log.txt",
        "jest 2>&1 | tee log",
    ] {
        package(&e, "", script);
        let said = blocked(&e, "npm test -- --maxWorkers=2");
        assert!(said.contains(CONFIG_ADVICE), "{script}: {said}");
    }
}

fn powershell(command: &str) -> Value {
    json!({"tool_name": "PowerShell", "tool_input": {"command": command}})
}

#[test]
fn powershell_text_that_only_mentions_a_runner_passes() {
    let e = Env::new();
    for cmd in [
        "$b = @'\nDon't forget:\nnpx jest\n'@\ngh pr create --body $b",
        "$b = @\"\nDon't say \"hi\":\nnpx jest\n\"@\nSet-Content n.md $b",
        "$b = @'\r\nDon't\r\nnpx jest `\r\n'@\r\nGet-ChildItem",
        "<#\nDon't run\nnpx jest\n#>\nGet-ChildItem",
        "Get-ChildItem <# npx jest; npm test #>",
        "# don't run; npx jest\nGet-ChildItem",
        "$b = @'\nnever closed\nnpx jest",
    ] {
        let out = e.run(PRE, &powershell(cmd));
        assert!(out.silent(), "should pass: {cmd}: {}", out.stderr);
    }
}

#[test]
fn a_real_call_after_powershell_text_is_still_blocked() {
    let e = Env::new();
    for cmd in [
        "$b = @'\nDon't\n'@\nnpx jest",
        "$b = @\"\nsay \"hi\"\n\"@; npx jest",
        "<# note #>\nnpx jest",
        "# opens nothing: @'\nnpx jest",
        "Write-Host \"<#\"; npx jest",
        "Write-Host '<#'; npx jest",
        "Write-Host \"a`\"b <#\"; npx jest",
        "Write-Host a`#b; npx jest",
        "npx jest # trailing",
    ] {
        assert_eq!(e.run(PRE, &powershell(cmd)).code, 2, "{cmd}");
    }
}

#[test]
fn a_bash_comment_that_mentions_a_runner_passes() {
    let e = Env::new();
    for cmd in [
        "# don't run; npx jest\nls",
        "ls # npx jest",
        "ls\n  # npm test && npx vitest\nls",
    ] {
        passes(&e, cmd);
    }
}

#[test]
fn npm_drops_a_script_flag_that_has_no_separator() {
    let e = Env::new();
    package(&e, "", "jest");
    for cmd in [
        "npm test --maxWorkers=2",
        "npm test --runInBand",
        "npm run test --maxWorkers=2",
        "npm t -i",
        "npm test --maxWorkers=2 -- --ci",
    ] {
        let said = blocked(&e, cmd);
        assert!(said.contains("npm test -- --maxWorkers="), "{cmd}: {said}");
    }
    passes(&e, "npm run test -- --maxWorkers=2");
    passes(&e, "npm --prefix . test -- --runInBand");
    // Not verified for these two, so their flags still count.
    passes(&e, "yarn test --maxWorkers=2");
    passes(&e, "pnpm test --maxWorkers=2");
}

#[test]
fn choosing_a_pool_does_not_bound_it() {
    let e = Env::new();
    for cmd in [
        "vitest run --pool=forks",
        "vitest run --pool=threads",
        "vitest run --pool forks",
        "vitest run --poolOptions.forks.minForks=1",
    ] {
        blocked(&e, cmd);
    }
    for cmd in [
        "vitest run --poolOptions.forks.maxForks=2",
        "vitest run --poolOptions.threads.maxThreads 2",
        "vitest run --pool=forks --poolOptions.forks.singleFork",
        "vitest run --poolOptions.threads.singleThread",
        "vitest run --pool=threads --no-file-parallelism",
    ] {
        passes(&e, cmd);
    }
}

#[test]
fn vitest_reads_a_root_config_from_a_subfolder() {
    let e = Env::new();
    package(&e, "packages/a", "vitest run");
    let from_a = |cmd: &str| {
        let mut p = bash(cmd);
        p["cwd"] = json!(e.proj.join("packages/a"));
        p
    };
    let capped = "export default {test: {maxWorkers: 2}}";
    // Above the repository: not its config.
    fs::write(e.root.join("vitest.config.ts"), capped).unwrap();
    for cmd in ["npx vitest run", "npm test"] {
        assert_eq!(e.run(PRE, &from_a(cmd)).code, 2, "{cmd}");
    }
    fs::write(e.proj.join("vitest.config.ts"), capped).unwrap();
    for cmd in ["npx vitest run", "npm test"] {
        assert!(e.run(PRE, &from_a(cmd)).silent(), "{cmd}");
    }
    passes(&e, "cd packages/a && npm test");
}

#[test]
fn jest_does_not_read_a_config_above_its_package() {
    let e = Env::new();
    package(&e, "packages/a", "jest");
    fs::write(e.proj.join("jest.config.js"), "({maxWorkers: 2})").unwrap();
    let mut p = bash("npx jest");
    p["cwd"] = json!(e.proj.join("packages/a"));
    assert_eq!(e.run(PRE, &p).code, 2);
}
