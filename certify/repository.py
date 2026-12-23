"""Read requirement references out of a Git history."""

import tempfile
from urllib.parse import urlparse

import git

from .documents import commit_record

ALLOWED_HOSTS = {"github.com", "gitlab.com", "bitbucket.org"}


def validate_repo_url(url: str) -> str:
    """Only allow public HTTPS hosts, so the server cannot be pointed at internal ones."""
    parsed = urlparse(url.strip())
    if parsed.scheme != "https" or parsed.netloc.lower() not in ALLOWED_HOSTS:
        raise ValueError(f"Repository URL must be https:// on {', '.join(sorted(ALLOWED_HOSTS))}")
    if not parsed.path.strip("/"):
        raise ValueError("Repository URL has no repository path")
    return parsed.geturl()


def read_commits(repo: git.Repo) -> list[dict]:
    records = (commit_record(c.hexsha, c.message, str(c.author)) for c in repo.iter_commits())
    return [record for record in records if record]


def read_remote_commits(url: str) -> list[dict]:
    """Clone only the history (no files) to a temporary folder and read it."""
    url = validate_repo_url(url)
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as folder:
        with git.Repo.clone_from(
            url,
            folder,
            multi_options=["--bare", "--filter=blob:none"],
            env={"GIT_TERMINAL_PROMPT": "0"},
        ) as repo:
            return read_commits(repo)
