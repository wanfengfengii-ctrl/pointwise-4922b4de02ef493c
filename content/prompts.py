from dataclasses import dataclass

from guide_contract import GuideError, require_fields, require_list, require_name


@dataclass(frozen=True)
class PromptSource:
    content_id: str
    text: str


def validate_prompt_sources(values):
    prompts = {}
    for value in require_list(values, 'prompts'):
        require_fields(value, ('content_id', 'text'), 'prompts[]')
        content_id = require_name(value['content_id'], 'content_id')
        text = value['text']
        if not isinstance(text, str) or not text.strip():
            raise GuideError(422, 'missing_prompt_text', content_id=content_id)
        if content_id in prompts:
            raise GuideError(422, 'duplicate_content_id', content_id=content_id)
        prompts[content_id] = PromptSource(content_id, text)
    return prompts


def init_prompt_tables(db):
    db.execute('''
        CREATE TABLE IF NOT EXISTS prompt_sources (
            content_id TEXT PRIMARY KEY,
            text TEXT NOT NULL
        )
    ''')


def store_prompt_sources(db, prompts):
    db.executemany('''
        INSERT INTO prompt_sources (content_id, text) VALUES (?, ?)
        ON CONFLICT(content_id) DO UPDATE SET text = excluded.text
    ''', ((prompt.content_id, prompt.text) for prompt in prompts))


def load_prompt_sources(db, content_ids):
    prompts = {}
    for content_id in sorted(set(content_ids)):
        row = db.execute('SELECT text FROM prompt_sources WHERE content_id = ?',
                         (content_id,)).fetchone()
        if row is not None:
            prompts[content_id] = PromptSource(content_id, row['text'])
    return prompts
