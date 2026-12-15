// Compare the same visible query in adjacent Search Console windows.
// Records are TSV with query, impressions, clicks and average position.
use std::collections::BTreeMap;
use std::io::{self, BufRead};
fn action(pos: f64) -> &'static str {
    if pos <= 3.0 {
        "Protect and monitor"
    } else if pos <= 10.0 {
        "Review result snippet"
    } else if pos <= 20.0 {
        "Strengthen answer and contextual links"
    } else if pos <= 40.0 {
        "Compare intent and competing offers"
    } else {
        "Investigate relevance and discovery"
    }
}
fn main() {
    let mut prior = BTreeMap::new();
    for row in io::stdin().lock().lines().map_while(Result::ok) {
        let fields: Vec<_> = row.split('\t').collect();
        if fields.len() != 5 {
            continue;
        }
        let Ok(pos) = fields[4].parse::<f64>() else {
            continue;
        };
        if fields[0] == "previous" {
            prior.insert(fields[1].to_owned(), pos);
            continue;
        }
        let change = match prior.remove(fields[1]) {
            Some(p) => format!("{:+.1}", p - pos),
            None => "Newly visible".to_owned(),
        };
        println!(
            "{}\t{}\t{}\t{:.1}\t{}\t{}",
            fields[1],
            fields[2],
            fields[3],
            pos,
            change,
            action(pos)
        );
    }
    for (q, _) in prior {
        println!(
            "{}\t—\t—\t—\tNot observed\tCheck query suppression and demand",
            q
        );
    }
}
#[test]
fn boundaries() {
    assert_eq!(action(3.0), "Protect and monitor");
    assert_eq!(action(10.0), "Review result snippet");
    assert!(action(40.1).starts_with("Investigate"));
}
