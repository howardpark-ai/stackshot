## description anchors
A project's anchors (project="projects/<slug>" or "infra/<slug>"): what is watched for it, a GitHub issue/PR, releases
or repo root, a Slack, Drive, Gmail (gmail:q:<query>) or Notion URL, or machine:<name>; a refusal gives the shapes.
add scopes every URL to every id in items (open items; none = project-wide); with no add or remove it lists. A notice
is information, never {{OWNER}}'s approval.
Right calls: anchors(project="projects/widgets")
anchors(project="projects/widgets", add=["https://github.com/acme/widgets/pull/12"], items=["<board name>#N"])
anchors(project="projects/widgets", remove=["https://github.com/acme/widgets/pull/12"])
