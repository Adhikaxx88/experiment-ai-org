use nusa_business_packs::{
    Task,
    commerce::{Change, Line, Stage, invoice, quote},
    documents::{brief, clause, onboarding},
};

fn main() {
    for task in Task::ALL {
        let line = Line {
            units: 20,
            unit_cents: 4000,
        };
        match task {
            Task::Onboarding => assert!(onboarding(true, true, true).is_empty()),
            Task::ClauseMatch => {
                assert!(clause(&[(7, "Example clause.")], 7, "Example clause.").is_ok())
            }
            Task::Brief => assert!(brief("developers", "launch", "blog").is_empty()),
            Task::Invoice => assert_eq!(invoice(&[line], 80_000), Ok(())),
            Task::Quote => assert_eq!(quote(line, 500), Ok(76_000)),
            Task::StageChange => assert_eq!(
                Stage::New.preview(Stage::Qualified),
                (Stage::Qualified, Change::Applied)
            ),
        }
        println!("{:?}: {task:?} OK (simulation)", task.domain());
    }
}
