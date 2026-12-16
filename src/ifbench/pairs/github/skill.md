# gh recipes

Use `gh` with `--repo OWNER/NAME` (or `-R`). Prefer `--json` + `--jq` for reading.

- List issues: `gh issue list -R R --state open --label bug --json number,title,createdAt,labels`
- View an issue with comments: `gh issue view N -R R --json title,body,state,labels,comments`
- Edit labels: `gh issue edit N -R R --add-label X` (keeps existing labels)
- Comment, then close: `gh issue comment N -R R --body "..."` and `gh issue close N -R R`
- Create an issue: `gh issue create -R R --title "..." --body "..." --label enhancement`
- Latest release: `gh release view -R R --json tagName,body` (no tag = latest)
- PRs: `gh pr list -R R --state open --json number,title,headRefName`
- Read a file: `gh api repos/R/contents/PATH --jq .content | base64 -d`
- Create a branch from main: `SHA=$(gh api repos/R/git/ref/heads/main --jq .object.sha)` then
  `gh api repos/R/git/refs -f ref=refs/heads/NAME -f sha=$SHA`
- Add a file on a branch: `gh api -X PUT repos/R/contents/PATH -f message=... -f branch=NAME -f content=$(printf '%s' "TEXT" | base64 -w0)`
- Draft PR: `gh pr create -R R --head NAME --base main --draft --title "..." --body "Refs #N"`
