"""Club trophies, computed live from existing fixture data — mirrors the philosophy
of players/rating_engine.py: no separate trophy log to keep in sync, everything
derives from FixtureCompetition.winner/winner_trophy and FixtureMatch results.
"""
from django.db.models import Q

from auction.models import FixtureCompetition, FixtureMatch


def get_team_match_record(team):
    """A single team's own match record — win rate and tournament count are
    inherently per-team (a club can own several teams with wildly different
    records), so this is the building block both the club aggregate and the
    per-team club-detail listing use."""
    matches = FixtureMatch.objects.filter(
        Q(home_team=team) | Q(away_team=team), status='completed'
    )
    record = {'matches_played': 0, 'wins': 0, 'draws': 0, 'losses': 0, 'goals_for': 0, 'goals_against': 0}
    for m in matches:
        is_home = m.home_team_id == team.id
        own = m.home_score if is_home else m.away_score
        opp = m.away_score if is_home else m.home_score
        record['matches_played'] += 1
        record['goals_for'] += own
        record['goals_against'] += opp
        if own > opp:
            record['wins'] += 1
        elif own == opp:
            record['draws'] += 1
        else:
            record['losses'] += 1
    record['tournaments_played'] = team.fixture_competitions.count()
    record['win_rate'] = (
        round((record['wins'] / record['matches_played']) * 100) if record['matches_played'] else 0
    )
    return record


def get_club_trophy_history(club, public_only=False):
    """Every completed, trophy-awarded FixtureCompetition one of the club's teams
    won OR placed runner-up in, newest first. A placement with no shelf trophy
    picked doesn't belong in a showcase, so those are excluded entirely (not
    just the win/runner-up count) — each entry is tagged 'placement':
    'winner' | 'runner_up' so the frontend can style/label them differently.

    public_only=True additionally drops trophies the club itself has hidden from
    its public profile (winner_trophy_hidden / runner_up_trophy_hidden, toggled
    from the club's self-service portal) — used by the public serializer. The
    manager and club portal pass public_only=False so a hidden trophy still
    shows (for management), just flagged.
    """
    team_ids = list(club.teams.values_list('id', flat=True))
    if not team_ids:
        return []

    winner_qs = (
        FixtureCompetition.objects.filter(
            winner_id__in=team_ids, status='completed', winner_trophy__isnull=False,
        )
        .select_related('winner', 'winner_trophy', 'season')
    )
    runner_up_qs = (
        FixtureCompetition.objects.filter(
            runner_up_id__in=team_ids, status='completed', runner_up_trophy__isnull=False,
        )
        .select_related('runner_up', 'runner_up_trophy', 'season')
    )
    if public_only:
        winner_qs = winner_qs.filter(winner_trophy_hidden=False)
        runner_up_qs = runner_up_qs.filter(runner_up_trophy_hidden=False)

    entries = [
        {
            'competition_id': comp.id,
            'placement': 'winner',
            'title': comp.title,
            'season_name': comp.season.name if comp.season_id else None,
            'team_name': comp.winner.name,
            'awarded_at': comp.created_at.isoformat(),
            'trophy_hidden': comp.winner_trophy_hidden,
            'trophy': {
                'id': comp.winner_trophy.id,
                'title': comp.winner_trophy.title,
                'description': comp.winner_trophy.description,
                'photo': comp.winner_trophy.photo.url if comp.winner_trophy.photo else None,
            },
        }
        for comp in winner_qs
    ] + [
        {
            'competition_id': comp.id,
            'placement': 'runner_up',
            'title': comp.title,
            'season_name': comp.season.name if comp.season_id else None,
            'team_name': comp.runner_up.name,
            'awarded_at': comp.created_at.isoformat(),
            'trophy_hidden': comp.runner_up_trophy_hidden,
            'trophy': {
                'id': comp.runner_up_trophy.id,
                'title': comp.runner_up_trophy.title,
                'description': comp.runner_up_trophy.description,
                'photo': comp.runner_up_trophy.photo.url if comp.runner_up_trophy.photo else None,
            },
        }
        for comp in runner_up_qs
    ]
    entries.sort(key=lambda e: e['awarded_at'], reverse=True)
    return entries


def get_club_trophy_counts(club):
    """Cheap {trophies_count, runner_ups_count, teams_count} — no per-match loop,
    safe to call once per club in a list view. trophies_count matches what the
    showcase displays (awarded trophies only, not every competition win)."""
    team_ids = list(club.teams.values_list('id', flat=True))
    if not team_ids:
        return {'teams_count': 0, 'trophies_count': 0, 'runner_ups_count': 0}
    return {
        'teams_count': len(team_ids),
        'trophies_count': FixtureCompetition.objects.filter(
            winner_id__in=team_ids, status='completed', winner_trophy__isnull=False,
        ).count(),
        'runner_ups_count': FixtureCompetition.objects.filter(
            runner_up_id__in=team_ids, status='completed'
        ).count(),
    }


def get_club_aggregate_stats(club):
    """Full match record summed across every team the club owns — each team's
    own matches are counted independently, same as the per-team counting
    FixtureManager's league table already does. Heavier than
    get_club_trophy_counts (loops every completed match), so only used on the
    club detail page, not the list.

    win_rate is deliberately NOT included here — averaging it across teams
    with very different match counts would be misleading, so it's only ever
    shown per-team (see get_team_match_record / ClubTeamSerializer).
    tournaments_played counts each competition once even if more than one of
    the club's teams played in it.
    """
    teams = list(club.teams.all())
    stats = {
        **get_club_trophy_counts(club),
        'tournaments_played': 0,
        'matches_played': 0,
        'wins': 0,
        'draws': 0,
        'losses': 0,
        'goals_for': 0,
        'goals_against': 0,
    }
    if not teams:
        return stats

    stats['tournaments_played'] = FixtureCompetition.objects.filter(
        teams__in=[t.id for t in teams]
    ).distinct().count()

    for team in teams:
        record = get_team_match_record(team)
        stats['matches_played'] += record['matches_played']
        stats['wins'] += record['wins']
        stats['draws'] += record['draws']
        stats['losses'] += record['losses']
        stats['goals_for'] += record['goals_for']
        stats['goals_against'] += record['goals_against']

    return stats


def get_club_players(club):
    """Players who have ever been rostered to one of the club's teams
    (verified profiles only). Matches on ANY roster entry tied to a club
    team, not just the player's latest entry overall — a club can be linked
    to teams from already-completed seasons, and a player who has since
    moved on to a newer, non-club team should still show up here."""
    from auction.models import FixtureRosterEntry
    from players.models import PlayerProfile

    team_ids = set(club.teams.values_list('id', flat=True))
    if not team_ids:
        return []

    candidate_profile_ids = (
        FixtureRosterEntry.objects.filter(team_id__in=team_ids, profile__isnull=False)
        .values_list('profile_id', flat=True)
        .distinct()
    )

    players = []
    for profile in PlayerProfile.objects.filter(id__in=list(candidate_profile_ids), is_verified=True):
        latest_club_entry = (
            FixtureRosterEntry.objects.filter(profile=profile, team_id__in=team_ids)
            .select_related('team')
            .order_by('-created_at')
            .first()
        )
        players.append({
            'id': profile.id,
            'player_id': profile.player_id,
            'name': profile.name,
            'position': profile.position,
            'photo': profile.photo.url if profile.photo else None,
            'rating': profile.rating,
            'team_name': latest_club_entry.team.name,
        })

    players.sort(key=lambda p: p['name'])
    return players
