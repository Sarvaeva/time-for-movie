"""Rebuild editorial metrics from committed post versions and publication evidence."""
import datetime as dt
import json
import os
from pathlib import Path
import re
import subprocess

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
TEST_BLOBS = {'00758780cbcfc89e2537a92376ea48caf28ffee5'}
PUBLISH_PATH = '.github/workflows/publish.yml'


def git(*args):
    return subprocess.check_output(['git', *args], cwd=ROOT, stderr=subprocess.DEVNULL, text=True).strip()


def material(commit):
    try:
        blob = git('rev-parse', f'{commit}:post.txt')
        body = git('show', f'{commit}:post.txt')
        subject = git('show', '-s', '--format=%s', commit)
    except subprocess.CalledProcessError:
        return None, 'unavailable'
    if not body or body == '#!html':
        return None, 'empty'
    if blob in TEST_BLOBS or subject.lower().startswith('[test]'):
        return blob, 'test'
    return blob, 'editorial'


def prepared_versions():
    versions = set()
    for commit in git('log', '--format=%H', '--', 'post.txt').splitlines():
        blob, kind = material(commit)
        if kind == 'editorial':
            versions.add(blob)
    return versions


def parse_publication(log):
    ids = re.findall(r'(?m)\bPublished\. Message ID:\s*(\d+)\s*$', log)
    links = re.findall(r'(?m)\bPublished link:\s*(https://t\.me/[A-Za-z0-9_]+/\d+)\s*$', log)
    return (int(ids[-1]) if ids else None, links[-1] if links else None)


def refresh_events(events):
    import requests
    repo = os.environ['GITHUB_REPOSITORY']
    api = os.environ.get('GITHUB_API_URL', 'https://api.github.com')
    session = requests.Session()
    session.headers.update({'Authorization': 'Bearer ' + os.environ['GH_TOKEN'], 'Accept': 'application/vnd.github+json', 'X-GitHub-Api-Version': '2022-11-28'})

    def get(path):
        response = session.get(f'{api}/repos/{repo}/{path}', timeout=30)
        response.raise_for_status()
        return response

    def pages(path, key):
        page = 1
        while True:
            sep = '&' if '?' in path else '?'
            items = get(f'{path}{sep}per_page=100&page={page}').json()[key]
            yield from items
            if len(items) < 100:
                break
            page += 1

    for run in pages('actions/runs?branch=main', 'workflow_runs'):
        if run['path'].split('@')[0] != PUBLISH_PATH:
            continue
        for attempt in range(1, run['run_attempt'] + 1):
            key = f"{run['id']}:{attempt}"
            if key in events:
                continue
            info = run if attempt == run['run_attempt'] else get(f"actions/runs/{run['id']}/attempts/{attempt}").json()
            if info['status'] != 'completed':
                continue
            blob, kind = material(info['head_sha'])
            message_id, link = None, None
            job_path = f"actions/runs/{run['id']}/attempts/{attempt}/jobs"
            for job in pages(job_path, 'jobs'):
                if job['name'] != 'publish':
                    continue
                try:
                    log = get(f"actions/jobs/{job['id']}/logs").text
                except requests.HTTPError as exc:
                    if exc.response.status_code not in (404, 410):
                        raise
                    continue
                mid, url = parse_publication(log)
                if mid is not None:
                    message_id, link = mid, url
            events[key] = {
                'run_id': run['id'], 'attempt': attempt, 'commit': info['head_sha'],
                'workflow_url': run['html_url'], 'conclusion': info['conclusion'],
                'material_blob': blob, 'kind': kind, 'message_id': message_id, 'telegram_url': link,
            }
    return events


def summarize(events, versions):
    records = list(events.values())
    published = [e for e in records if e['message_id'] is not None and e['kind'] == 'editorial']
    tests = [e for e in records if e['message_id'] is not None and e['kind'] == 'test']
    # Deduplicate Telegram confirmations, not workflow attempts.
    unique = {e['message_id']: e for e in published}
    published_versions = {e['material_blob'] for e in published}
    return {
        'project': 'Time for Movie',
        'updated_at': dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'),
        'materials': {
            'prepared_versions': len(versions | published_versions),
            'published_versions': len(published_versions),
            'published_posts': len(unique),
            'ai_drafts_created': None,
            'sent_for_revision': None,
            'rejected': None,
        },
        'automation': {
            'publication_attempts': len(records),
            'failed_attempts': sum(e['conclusion'] in ('failure', 'timed_out', 'startup_failure') for e in records),
            'test_posts': len({e['message_id'] for e in tests}),
            'successful_runs_without_message_id': sum(e['conclusion'] == 'success' and e['message_id'] is None for e in records),
        },
        'published_links': sorted({e['telegram_url'] for e in published if e['telegram_url']}),
        'published_evidence': [dict(message_id=e['message_id'], workflow_url=e['workflow_url'], telegram_url=e['telegram_url']) for e in sorted(unique.values(), key=lambda e: e['message_id'])],
        'notes': [
            'Prepared means distinct nonempty committed post.txt versions, not distinct films or AI generations.',
            'Test posts are excluded from editorial materials and identified by the historical test blob or a [test] commit prefix.',
            'Publication requires an explicit Telegram message ID in the workflow log.',
            'A successful run without a message ID is not counted as a verified editorial publication.',
            'Null denotes an editorial or AI metric not instrumented by the repository.',
        ],
    }


def write_json(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def main():
    DATA.mkdir(exist_ok=True)
    event_path = DATA / 'publication_events.json'
    events = json.loads(event_path.read_text(encoding='utf-8')) if event_path.exists() else {}
    events = refresh_events(events)
    stats = summarize(events, prepared_versions())
    write_json(event_path, events)
    # Avoid an unnecessary statistics commit when only the refresh time changed.
    stats_path = DATA / 'stats.json'
    if stats_path.exists():
        old = json.loads(stats_path.read_text(encoding='utf-8'))
        if {k: v for k, v in old.items() if k != 'updated_at'} == {k: v for k, v in stats.items() if k != 'updated_at'}:
            stats['updated_at'] = old['updated_at']
    write_json(stats_path, stats)
    print(json.dumps(stats, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
