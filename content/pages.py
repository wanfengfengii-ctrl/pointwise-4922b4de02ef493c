from dataclasses import dataclass

from guide_contract import GuideError, require_fields, require_list, require_name


@dataclass(frozen=True)
class DraftPage:
    page_id: str
    content_id: str


def validate_pages(values):
    pages = {}
    for value in require_list(values, 'pages'):
        require_fields(value, ('page_id', 'content_id'), 'pages[]')
        page_id = require_name(value['page_id'], 'page_id')
        content_id = require_name(value['content_id'], 'content_id')
        if page_id in pages:
            raise GuideError(422, 'duplicate_page_id', page_id=page_id)
        pages[page_id] = DraftPage(page_id, content_id)
    if not pages:
        raise GuideError(422, 'draft_has_no_pages')
    return pages


def check_prompt_references(pages, prompts):
    for page in sorted(pages.values(), key=lambda item: item.page_id):
        if page.content_id not in prompts:
            raise GuideError(422, 'prompt_not_found', page_id=page.page_id,
                             content_id=page.content_id)
