# The gate on pull requests

The gate checks the Terraform that a pull request changes. It answers with one comment that shows the seal and the open checks, and it blocks the merge while a line is open. It needs no server, no key and no AWS account. The checks run on GitHub's own machines, in the same sandbox as everywhere else in Pulli.

## Set it up

1. Add two workflows. The first checks, and has no right to write anything. The second writes the comment, and never runs code from the pull request.

   `.github/workflows/pulli.yml`

   ```yaml
   name: Pulli
   on:
     pull_request:
     push:
       branches: [main]
   permissions:
     contents: read
   jobs:
     pulli:
       name: Pulli
       runs-on: ubuntu-24.04
       timeout-minutes: 15
       steps:
         - uses: venkat200709/pulli-gate@main
   ```

   `.github/workflows/pulli-comment.yml`

   ```yaml
   name: Pulli comment
   on:
     workflow_run:
       workflows: [Pulli]
       types: [completed]
   permissions: {}
   jobs:
     comment:
       if: github.event.workflow_run.event != 'workflow_dispatch'
       runs-on: ubuntu-24.04
       permissions:
         actions: read
         contents: write
         pull-requests: write
         security-events: write
       steps:
         - uses: venkat200709/pulli-gate/comment@main
   ```

   Write the full commit instead of `main` when you use this for real work, so that nobody can change what runs.

2. In the repository's settings, under Rules, protect `main`: ask for a pull request, and require the status check `Pulli`. GitHub's free plan offers this for public repositories. In a private one the check still fails visibly, and people can still press merge.

3. Give the folder `.github` an owner in `CODEOWNERS`, and require the owner's review. A pull request can change its own workflow, and GitHub then runs the changed one. The gate's comment says so when that happens, but only a person can stop it.

Leave out the `paths` filter. A required check that never starts blocks every merge. When no Terraform changed, the gate says so and passes within a minute or two.

## What it checks

Every folder with Terraform is a stack. A module in the same repository is checked as part of every stack that uses it, with the values that the stack gives it, and a finding names the file inside the module. A change in a module checks those stacks again. A folder that Pulli cannot check, such as one that loads a module from a registry, blocks, so nothing passes unseen. Name it under `ignore` to leave it out. The gate checks each stack in which a file changed, whole, not only the changed lines. At most 20 stacks in one pull request. After a merge it checks every stack on `main`, so that GitHub can tell a new finding from an old one.

| Result | Meaning |
|---|---|
| Ready to merge | Every check that applies holds, or a person has accepted the risk |
| Not ready to merge | At least one check is open, or Pulli cannot read the stack |
| Nothing to check | No Terraform changed |
| Not checked | The rules file is wrong, or Pulli itself failed. This also blocks |

Terraform reads `terraform.tfvars` and files that end in `.auto.tfvars` by itself, and so does Pulli. Other files with values are not read, because only the command that deploys knows which one counts.

Pulli says no to what it cannot judge: modules from a registry or another repository, `.tf.json` files, a variable without a value, and anything the screen refuses. The checks know the 32 controls that Pulli knows. The list is on the page Controls.

To close a line, change the code, or let `pulli fix <folder>` do it. Then read what changed, and push it. `pulli fix` does not repair a stack with modules or files with values yet, because one block can serve several stacks. `pulli fix` is part of the [full Pulli](https://github.com/venkat200709/pulli/blob/main/docs/command-line.md).

## Rules of your own

`.pulli.yaml` in the root of the repository:

```yaml
stacks:
  - infrastructure/**
ignore:
  - infrastructure/experiments
accepted:
  - stack: infrastructure/website
    control: s3-block-public-access
    resource: aws_s3_bucket.website
    reason: This bucket holds the public website, and nothing else
    owner: web-team
    expires: 2027-06-30
```

The gate takes this file from the branch the pull request goes into. A pull request cannot excuse itself: a new accepted risk counts after its own merge.

An accepted risk stays visible. The dot gets a slash, the line stays open, and the comment names the owner, the reason and the last day. After that day the check blocks again.

## What stays on record

- The comment, one for each pull request, renewed with every push.
- The run keeps `pulli-gate` for 30 days: `gate.json`, `pulli.sarif`, and the evidence of every stack with its checksums.
- The seals are files on the branch `pulli-seals`, because a comment can only show a picture that has an address.
- In a public repository the open checks also appear under Security, and beside the code of a pull request.

## Why two workflows

A pull request from a stranger is hostile until somebody has read it. The first workflow handles it without rights and without secrets: `pull_request`, never `pull_request_target`. It reads the files as text from Git, does not follow links, and runs Terraform only in the sandbox, without a network. What it hands over is a result file. The second workflow has the right to comment and treats that file as text from a stranger: it checks its form, takes the titles of the checks from its own library, and compares the result with what GitHub says about the run.
