//! Filter i3status's newline-oriented i3bar stream. No hardware polling.
use serde_json::Value;
use std::io::{self, BufRead, Read, Write};

const LIMIT: usize = 1024 * 1024;
const ICONS: [char; 5] = ['\u{f244}', '\u{f243}', '\u{f242}', '\u{f241}', '\u{f240}'];
const CHARGE: char = '\u{f0e7}';

// Integer cutoffs mean that the fractional digits cannot change the icon.
fn percentage(text: &str) -> Option<u8> {
    for (pos, _) in text.match_indices('%') {
        let prefix = text[..pos].trim_end();
        let number = prefix
            .rsplit(|c: char| !c.is_ascii_digit() && c != '.' && c != ',')
            .next()?;
        let mut parts = number.split(['.', ',']);
        let whole = parts.next()?;
        let fraction = parts.next();
        if prefix[..prefix.len() - number.len()].ends_with('-')
            || parts.next().is_some()
            || fraction == Some("")
            || whole.is_empty()
        {
            continue;
        }
        if let Ok(value @ 0..=100) = whole.parse::<u8>() {
            if value < 100 || fraction.unwrap_or("").bytes().all(|b| b == b'0') {
                return Some(value);
            }
        }
    }
    None
}

fn adapt(block: &mut Value) -> bool {
    if block.get("name").and_then(Value::as_str) != Some("battery") {
        return false;
    }
    let Some(Value::String(text)) = block.get_mut("full_text") else {
        return false;
    };
    let Some(value) = percentage(text) else {
        return false;
    };
    let icon = ICONS[[15, 35, 60, 85].partition_point(|&n| n <= value)];
    if text.contains(&ICONS[..]) {
        *text = text.replace(&ICONS[..], &icon.to_string());
    } else if text.contains(CHARGE) {
        *text = text.replacen(CHARGE, &format!("{CHARGE} {icon}"), 1);
    } else {
        return false;
    }
    true
}

fn frame(line: &[u8], out: &mut impl Write) -> io::Result<()> {
    let data = line.trim_ascii_start();
    let body = data.strip_prefix(b",").unwrap_or(data).trim_ascii_start();
    if body.starts_with(b"[") {
        if let Ok(mut blocks) = serde_json::from_slice::<Vec<Value>>(body) {
            let mut changed = false;
            for block in &mut blocks {
                changed |= adapt(block);
            }
            if changed {
                out.write_all(&line[..line.len() - body.len()])?;
                serde_json::to_writer(&mut *out, &blocks)?;
                if line.ends_with(b"\r\n") {
                    out.write_all(b"\r\n")?;
                } else if line.ends_with(b"\n") {
                    out.write_all(b"\n")?;
                }
                return Ok(());
            }
        }
    }
    out.write_all(line)
}

fn filter(mut input: impl BufRead, mut out: impl Write) -> io::Result<()> {
    let mut line = Vec::new();
    let mut passthrough = false;
    loop {
        line.clear();
        let read = input
            .by_ref()
            .take(LIMIT as u64 + 1)
            .read_until(b'\n', &mut line)?;
        if read == 0 {
            return Ok(());
        }
        // Never treat the tail of an oversized record as a new frame.
        if passthrough || read > LIMIT {
            out.write_all(&line)?;
            passthrough = !line.ends_with(b"\n");
        } else {
            frame(&line, &mut out)?;
        }
        out.flush()?;
    }
}

fn main() -> io::Result<()> {
    let input = io::stdin();
    let output = io::stdout();
    match filter(input.lock(), io::BufWriter::new(output.lock())) {
        Err(e) if e.kind() == io::ErrorKind::BrokenPipe => Ok(()),
        result => result,
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use serde_json::json;

    fn replay(bytes: &[u8]) -> Vec<u8> {
        let mut output = Vec::new();
        filter(bytes, &mut output).unwrap();
        output
    }

    #[test]
    fn levels_and_locale() {
        for (value, index) in [
            ("0", 0),
            ("14.99", 0),
            ("15", 1),
            ("34,9", 1),
            ("35", 2),
            ("59.99", 2),
            ("60", 3),
            ("84,999", 3),
            ("85", 4),
            ("100.0", 4),
        ] {
            let mut block = json!({"name":"battery","full_text":format!("{} {value} %",ICONS[0])});
            assert!(adapt(&mut block));
            assert_eq!(block["full_text"], format!("{} {value} %", ICONS[index]));
        }
    }

    #[test]
    fn header_errors_non_battery_and_missing_values_pass_verbatim() {
        let input = concat!(
            "{\"version\":1,\"click_events\":true}\n[\n",
            "  [ ]\n,[null, 2, {\"name\":\"battery\", \"full_text\":null}]\n",
            ",[{\"name\":\"volume\",\"full_text\":\"\\uf243 88%\"}]\n",
            ",[{\"name\":\"battery\",\"full_text\":\"No battery\"}]\n",
            ",[{\"name\":\"battery\",\"full_text\":\"\\uf243 -5%\"}]\n",
            ",[{\"name\":\"battery\",\"full_text\":\"\\uf243 100.1%\"}]\n",
            ",broken\n]\n"
        );
        assert_eq!(replay(input.as_bytes()), input.as_bytes());
        assert_eq!(replay(b",[\xff]\n"), b",[\xff]\n");
    }

    #[test]
    fn preserve_markup_multiple_batteries_and_unknown_fields() {
        let input = "  , [{\"name\":\"battery\",\"full_text\":\"<span>\\uf0e7</span> 72%\",\"x\":1234567890123456789012345},null,{\"name\":\"battery\",\"urgent\":true,\"color\":\"#ff6666\",\"full_text\":\"\\uf243 3%\"}]\r\n";
        let output = replay(input.as_bytes());
        assert!(output.starts_with(b"  , [") && output.ends_with(b"\r\n"));
        let mut expected: Value = serde_json::from_str(&input[4..]).unwrap();
        expected[0]["full_text"] = json!("<span>\u{f0e7} \u{f241}</span> 72%");
        expected[2]["full_text"] = json!("\u{f244} 3%");
        assert_eq!(
            serde_json::from_slice::<Value>(&output[4..]).unwrap(),
            expected
        );
        assert_eq!(replay(&output), output);
    }

    #[test]
    fn oversized_line_stays_intact_and_next_frame_recovers() {
        let valid = b",[{\"name\":\"battery\",\"full_text\":\"\\uf243 61%\"}]";
        let mut input = vec![b' '; LIMIT + 1];
        input.extend(valid);
        input.push(b'\n');
        let cutoff = input.len();
        input.extend(valid);
        let output = replay(&input);
        assert_eq!(&output[..cutoff], &input[..cutoff]);
        assert!(std::str::from_utf8(&output[cutoff..])
            .unwrap()
            .contains('\u{f241}'));
        assert!(!output.ends_with(b"\n"));
    }
}
