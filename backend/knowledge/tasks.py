"""Background jobs for the documentation knowledge base.

Each App can link Git repositories. The Markdown files listed on a
repository are fetched here and split into sections, so a search returns
the relevant part of a file rather than the whole file.

Fetching uses the raw file address that GitHub serves, which is the same
thing your browser downloads when you click "Raw" on a file.
"""

import hashlib
from urllib.error import HTTPError, URLError
from urllib.request import urlopen

from celery import shared_task
from django.utils import timezone

GITHUB_PREFIX = "https://github.com/"
RAW_PREFIX = "https://raw.githubusercontent.com/"


def _raw_url(repo_url, path, branch):
    """Turn a GitHub page address into the address of the raw file."""
    owner_repo = repo_url.rstrip("/")[len(GITHUB_PREFIX):]
    return f"{RAW_PREFIX}{owner_repo}/{branch}/{path}"


def _fetch(url, timeout=20):
    with urlopen(url, timeout=timeout) as response:
        return response.read().decode("utf-8")


@shared_task
def sync_repo(repo_id):
    """Pull the Markdown files listed on one linked repository."""
    from knowledge.models import Document, GitRepo
    from knowledge.services import reindex_document, split_markdown_into_sections

    repo = GitRepo.objects.filter(id=repo_id).select_related("app").first()
    if repo is None:
        return "repository no longer exists"

    # Only addresses we recognise are fetched. Without this check a
    # maintainer could point the server at any address on the network,
    # including ones only the server can reach.
    if not repo.url.startswith(GITHUB_PREFIX):
        return f"skipped {repo.url}: only GitHub repositories are supported"

    paths = [p.strip() for p in repo.paths.split(",") if p.strip()]
    if not paths:
        paths = ["README.md"]

    updated = 0
    for path in paths:
        text = None
        for branch in ("main", "master"):
            try:
                text = _fetch(_raw_url(repo.url, path, branch))
                break
            except (HTTPError, URLError, UnicodeDecodeError, ValueError):
                continue
        if text is None:
            continue

        # If the file has not changed since last time there is nothing to
        # do. Comparing a hash is cheaper than comparing the whole text.
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()

        document, _created = Document.objects.get_or_create(
            app=repo.app,
            repo=repo,
            path=path,
            defaults={"title": path, "source": Document.GIT},
        )
        if document.content_hash == digest:
            continue

        document.body = text
        document.content_hash = digest
        document.source = Document.GIT
        document.is_stale = False
        document.save()

        split_markdown_into_sections(document)
        reindex_document(document)
        updated += 1

    repo.last_synced_at = timezone.now()
    repo.save(update_fields=["last_synced_at"])
    return f"{repo.url}: {updated} documents updated"


@shared_task
def sync_all_repos():
    """Queue a sync for every linked repository.

    Celery beat runs this on a schedule. It only queues the individual
    jobs, so one slow repository cannot hold up the others.
    """
    from knowledge.models import GitRepo

    repo_ids = list(GitRepo.objects.values_list("id", flat=True))
    for repo_id in repo_ids:
        sync_repo.delay(repo_id)
    return f"queued {len(repo_ids)} repositories"
