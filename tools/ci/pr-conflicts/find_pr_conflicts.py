"""
Find the other open pull requests that touch the same files as a given PR.

Reads the output of:

    gh pr list --state open --limit <n> --json number,files

and, if any other PR modifies a file this PR also modifies, writes a Markdown
message listing those PRs (most shared files first) to the output path. If
there are no overlaps, the output file is not written.

The message starts with a hidden marker so the workflow can find and update
its earlier comment instead of posting a new one on every push.
"""

import argparse
import json

MARKER = "<!-- pr-conflicts -->"
REPO = "memgraph/memgraph"
DEFAULT_LIST_LIMIT = 1000


def load_pr_inventory(json_path: str, target_pr_json_path: str = "") -> tuple[dict[int, set[str]], int, set[int]]:
    """
    Map each PR number in the `gh pr list` JSON to the set of paths it touches,
    returning (combined_mapping, listed_count, listed_pr_numbers).
    """
    with open(json_path, "r", encoding="utf-8") as f:
        prs = json.load(f)

    list_mapping = {pr["number"]: {file["path"] for file in pr.get("files") or []} for pr in prs}
    listed_numbers = set(list_mapping.keys())
    mapping = dict(list_mapping)
    if target_pr_json_path:
        with open(target_pr_json_path, "r", encoding="utf-8") as tf:
            target_pr = json.load(tf)
        if isinstance(target_pr, dict) and "number" in target_pr:
            mapping[target_pr["number"]] = {file["path"] for file in target_pr.get("files") or []}
    return mapping, len(prs), listed_numbers


def load_pr_files(json_path: str, target_pr_json_path: str = "") -> dict[int, set[str]]:
    """
    Map each PR number in the `gh pr list` JSON to the set of paths it touches.
    """
    mapping, _, _ = load_pr_inventory(json_path, target_pr_json_path)
    return mapping


def find_conflicts(pr_files: dict[int, set[str]], pr_number: int) -> list[tuple[int, int]]:
    """
    Return (other PR number, shared file count) for every other PR sharing at
    least one file with `pr_number`, most shared files first.
    """
    if pr_number not in pr_files:
        raise ValueError(f"PR #{pr_number} is absent from the open PR file inventory")
    own_files = pr_files[pr_number]

    conflicts = []
    for other, files in pr_files.items():
        if other == pr_number:
            continue
        shared = len(own_files & files)
        if shared:
            conflicts.append((other, shared))

    conflicts.sort(key=lambda c: (-c[1], c[0]))
    return conflicts


def build_message(conflicts: list[tuple[int, int]]) -> str:
    """
    Build the PR comment listing the conflicting PRs.

    PRs are linked through redirect.github.com rather than as `#1234` or a
    github.com URL, so GitHub doesn't add a "mentioned this" backlink to, or
    notify, every PR listed.
    """
    lines = [
        MARKER,
        "This PR has potential conflicts with the following other open pull requests which modify the same files:",
        "",
    ]
    for other, shared in conflicts:
        link = f"[#{other}](https://redirect.github.com/{REPO}/pull/{other})"
        lines.append(f"- {link}: {shared} file{'s' if shared != 1 else ''}")

    return "\n".join(lines) + "\n"


def main():
    parser = argparse.ArgumentParser(description="Find open PRs that modify the same files as a given PR.")
    parser.add_argument("json_path", type=str, help="Path to the `gh pr list --json number,files` output.")
    parser.add_argument("pr_number", type=int, help="Number of the PR to check.")
    parser.add_argument("output_path", type=str, help="Where to write the message, if there are conflicts.")
    parser.add_argument(
        "--target-pr-json",
        type=str,
        default="",
        help="Optional `gh pr view <num> --json number,files` payload to ensure target PR coverage beyond list limits.",
    )
    parser.add_argument(
        "--list-limit",
        type=int,
        default=DEFAULT_LIST_LIMIT,
        help="The --limit passed to `gh pr list` (default: 1000); hitting this count marks the inventory as possibly truncated.",
    )
    args = parser.parse_args()

    pr_files, list_count, listed_numbers = load_pr_inventory(args.json_path, args.target_pr_json)
    if args.pr_number not in pr_files:
        raise SystemExit(
            f"Error: PR #{args.pr_number} is missing from {args.json_path}; refusing to clear existing conflict warnings."
        )
    inventory_truncated = (args.pr_number not in listed_numbers) or (
        args.list_limit > 0 and list_count >= args.list_limit
    )
    conflicts = find_conflicts(pr_files, args.pr_number)
    if not conflicts:
        if inventory_truncated:
            raise SystemExit(
                f"Error: open PR inventory in {args.json_path} appears truncated "
                f"(listed={list_count}, limit={args.list_limit}, target_in_list={args.pr_number in listed_numbers}); "
                "refusing to treat an empty overlap as definitive or clear existing conflict warnings."
            )
        print(f"No open PRs share files with #{args.pr_number}.")
        return

    message = build_message(conflicts)
    with open(args.output_path, "w") as f:
        f.write(message)
    print(message)


if __name__ == "__main__":
    main()
