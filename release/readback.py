from guide_contract import GuideError
from release.snapshot import decode_release


def load_release(db, release_id):
    row = db.execute('SELECT snapshot FROM releases WHERE release_id = ?', (release_id,)).fetchone()
    if row is None:
        raise GuideError(404, 'release_not_found', release_id=release_id)
    return decode_release(row['snapshot'])


def lookup_frozen_page(release, page_id):
    for page in release.pages:
        if page.page_id == page_id:
            return page
    raise GuideError(404, 'page_not_found', page_id=page_id)
