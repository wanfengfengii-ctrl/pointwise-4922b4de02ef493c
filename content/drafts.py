from dataclasses import asdict, dataclass

from content.actions import DraftAction, validate_action_codes
from content.pages import DraftPage, check_prompt_references, validate_pages
from content.prompts import (PromptSource, init_prompt_tables, load_prompt_sources,
                             store_prompt_sources, validate_prompt_sources)
from guide_contract import GuideError, require_name


@dataclass(frozen=True)
class Draft:
    draft_id: str
    prompts: dict[str, PromptSource]
    pages: dict[str, DraftPage]
    actions: tuple[DraftAction, ...]

    def as_dict(self):
        return {
            'draft_id': self.draft_id,
            'prompts': [asdict(self.prompts[key]) for key in sorted(self.prompts)],
            'pages': [asdict(self.pages[key]) for key in sorted(self.pages)],
            'actions': [asdict(action) for action in self.actions],
        }


def init_draft_tables(db):
    init_prompt_tables(db)
    db.execute('CREATE TABLE IF NOT EXISTS drafts (draft_id TEXT PRIMARY KEY)')
    db.execute('''
        CREATE TABLE IF NOT EXISTS draft_pages (
            draft_id TEXT NOT NULL REFERENCES drafts(draft_id),
            page_id TEXT NOT NULL,
            content_id TEXT NOT NULL REFERENCES prompt_sources(content_id),
            PRIMARY KEY (draft_id, page_id)
        )
    ''')
    db.execute('''
        CREATE TABLE IF NOT EXISTS draft_actions (
            draft_id TEXT NOT NULL,
            source_page_id TEXT NOT NULL,
            code TEXT NOT NULL,
            target_page_id TEXT NOT NULL,
            PRIMARY KEY (draft_id, source_page_id, code),
            FOREIGN KEY (draft_id, source_page_id) REFERENCES draft_pages(draft_id, page_id)
        )
    ''')


def draft(db, draft_id, prompts, pages, actions):
    require_name(draft_id, 'draft_id')
    updates = validate_prompt_sources(prompts)
    draft_pages = validate_pages(pages)
    content_ids = {page.content_id for page in draft_pages.values()}
    sources = load_prompt_sources(db, content_ids - updates.keys())
    sources.update((key, updates[key]) for key in content_ids & updates.keys())
    check_prompt_references(draft_pages, sources)
    draft_actions = validate_action_codes(actions, draft_pages)

    store_prompt_sources(db, updates.values())
    db.execute('INSERT INTO drafts (draft_id) VALUES (?) ON CONFLICT DO NOTHING', (draft_id,))
    db.execute('DELETE FROM draft_actions WHERE draft_id = ?', (draft_id,))
    db.execute('DELETE FROM draft_pages WHERE draft_id = ?', (draft_id,))
    db.executemany('INSERT INTO draft_pages VALUES (?, ?, ?)',
                   ((draft_id, page.page_id, page.content_id) for page in draft_pages.values()))
    db.executemany('INSERT INTO draft_actions VALUES (?, ?, ?, ?)',
                   ((draft_id, action.source_page_id, action.code, action.target_page_id)
                    for action in draft_actions))
    return Draft(draft_id, sources, draft_pages, draft_actions).as_dict()


def load_draft(db, draft_id):
    if db.execute('SELECT 1 FROM drafts WHERE draft_id = ?', (draft_id,)).fetchone() is None:
        raise GuideError(404, 'draft_not_found', draft_id=draft_id)
    pages = {
        row['page_id']: DraftPage(row['page_id'], row['content_id'])
        for row in db.execute('SELECT page_id, content_id FROM draft_pages WHERE draft_id = ?',
                              (draft_id,))
    }
    sources = load_prompt_sources(db, (page.content_id for page in pages.values()))
    rows = db.execute('''
        SELECT source_page_id, code, target_page_id FROM draft_actions
        WHERE draft_id = ? ORDER BY source_page_id, code
    ''', (draft_id,))
    return Draft(draft_id, sources, pages, tuple(DraftAction(*row) for row in rows))
