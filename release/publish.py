from content.drafts import load_draft
from guide_contract import GuideError, require_list, require_name
from release.graph import build_graph
from release.readiness import check_readiness
from release.snapshot import encode_release, freeze_release


def init_release_tables(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS releases (
            release_id INTEGER PRIMARY KEY,
            snapshot TEXT NOT NULL
        )
    ''')


def publish_release(db, draft_id, entry_page_id, terminal_page_ids):
    require_name(draft_id, 'draft_id')
    require_name(entry_page_id, 'entry_page_id')
    ends = [require_name(value, 'terminal_page_ids[]')
            for value in require_list(terminal_page_ids, 'terminal_page_ids')]
    if not ends:
        raise GuideError(422, 'terminals_required')
    if len(set(ends)) != len(ends):
        raise GuideError(422, 'duplicate_terminal')
    source = load_draft(db, draft_id)
    graph = build_graph(source)
    problems = check_readiness(graph, entry_page_id, ends)
    if problems:
        raise GuideError(422, 'route_not_ready', problems=[item.as_dict() for item in problems])

    release = freeze_release(source, graph, entry_page_id, ends)
    result = db.execute('INSERT INTO releases (snapshot) VALUES (?)', (encode_release(release),))
    return {'release_id': result.lastrowid, 'release': release.as_dict()}
