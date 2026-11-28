import json
from dataclasses import dataclass


@dataclass(frozen=True)
class FrozenPage:
    page_id: str
    content_id: str
    text: str
    draft_id: str
    finished: bool
    actions: tuple[tuple[str, str], ...]

    def as_dict(self):
        return {
            'page_id': self.page_id,
            'content_id': self.content_id,
            'text': self.text,
            'source': {'draft_id': self.draft_id, 'page_id': self.page_id,
                       'content_id': self.content_id},
            'finished': self.finished,
            'actions': [{'code': code, 'target_page_id': target} for code, target in self.actions],
        }


@dataclass(frozen=True)
class FrozenRelease:
    draft_id: str
    entry_page_id: str
    pages: tuple[FrozenPage, ...]

    def as_dict(self):
        return {
            'draft_id': self.draft_id,
            'entry_page_id': self.entry_page_id,
            'pages': [page.as_dict() for page in self.pages],
        }


def freeze_release(draft, graph, entry_page_id, terminal_page_ids):
    ends = set(terminal_page_ids)
    pages = []
    for page_id in sorted(draft.pages):
        content_id = draft.pages[page_id].content_id
        prompt = draft.prompts[content_id]
        actions = tuple((action.code, action.target_page_id) for action in graph.outgoing[page_id])
        pages.append(FrozenPage(page_id, content_id, prompt.text, draft.draft_id,
                                page_id in ends, actions))
    return FrozenRelease(draft.draft_id, entry_page_id, tuple(pages))


def encode_release(release):
    return json.dumps(release.as_dict(), ensure_ascii=False)


def decode_release(snapshot):
    value = json.loads(snapshot)
    pages = tuple(
        FrozenPage(page['page_id'], page['content_id'], page['text'], page['source']['draft_id'],
                   page['finished'], tuple((action['code'], action['target_page_id'])
                                           for action in page['actions']))
        for page in value['pages']
    )
    return FrozenRelease(value['draft_id'], value['entry_page_id'], pages)
