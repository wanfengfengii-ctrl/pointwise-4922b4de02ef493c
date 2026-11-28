from dataclasses import asdict, dataclass

from attendance.activity import load_activity
from attendance.roster import load_roster
from attendance.status import list_activity_visits
from desk.journal import Submission, list_round_submissions
from desk.rounds import load_round
from release.readback import load_release, lookup_frozen_page
from release.snapshot import FrozenPage


@dataclass(frozen=True)
class RecordPage:
    submission: Submission
    source: FrozenPage
    destination: FrozenPage

    def as_dict(self):
        return {**asdict(self.submission), 'from': self.source.as_dict(),
                'to': self.destination.as_dict()}


def build_record_pages(db, round_id):
    releases = {}
    pages = []
    for submission in list_round_submissions(db, round_id):
        if submission.release_id not in releases:
            releases[submission.release_id] = load_release(db, submission.release_id)
        release = releases[submission.release_id]
        source = lookup_frozen_page(release, submission.from_page_id)
        destination = lookup_frozen_page(release, submission.to_page_id)
        pages.append(RecordPage(submission, source, destination))
    return tuple(pages)


def assemble_record(db, round_id, request_id):
    activity = load_activity(db, round_id)
    guide_round = load_round(db, round_id)
    roster = load_roster(db, activity.roster_id)
    visits = {visit.entry_id: visit for visit in list_activity_visits(db, round_id)}
    visitors = []
    for entry in roster.entries:
        visit = visits.get(entry.entry_id)
        visitors.append({'entry_id': entry.entry_id, 'name': entry.name,
                         'visit': None if visit is None else visit.as_dict()})
    return {'round_id': round_id, 'roster_id': activity.roster_id,
            'release_id': guide_round.release_id, 'seal_request_id': request_id,
            'visitors': visitors, 'pages': [page.as_dict() for page in build_record_pages(db, round_id)]}
