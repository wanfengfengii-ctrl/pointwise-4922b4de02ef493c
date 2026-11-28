from dataclasses import dataclass

from guide_contract import GuideError, require_fields, require_list, require_name


@dataclass(frozen=True)
class DraftAction:
    source_page_id: str
    code: str
    target_page_id: str


def validate_action_codes(values, pages):
    actions = {}
    for value in require_list(values, 'actions'):
        require_fields(value, ('source_page_id', 'code', 'target_page_id'), 'actions[]')
        source = require_name(value['source_page_id'], 'source_page_id')
        code = require_name(value['code'], 'code')
        target = require_name(value['target_page_id'], 'target_page_id')
        if source not in pages:
            raise GuideError(422, 'action_source_not_found', page_id=source, action_code=code)
        key = (source, code)
        if key in actions:
            raise GuideError(422, 'duplicate_action_code', page_id=source, action_code=code)
        actions[key] = DraftAction(source, code, target)
    return tuple(actions[key] for key in sorted(actions))
