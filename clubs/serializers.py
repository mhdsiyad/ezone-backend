from rest_framework import serializers

from auction.models import User

from .models import Club, Trophy
from .stats import (
    get_club_aggregate_stats, get_club_players, get_club_trophy_counts,
    get_club_trophy_history, get_team_match_record,
)


class TrophySerializer(serializers.ModelSerializer):
    class Meta:
        model = Trophy
        fields = ['id', 'title', 'description', 'photo', 'created_at']


class ClubSerializer(serializers.ModelSerializer):
    """Manager-facing list/edit — mirrors auction.serializers.TeamSerializer."""
    username = serializers.CharField(source='owner.username', read_only=True)
    teams = serializers.SerializerMethodField()
    teams_count = serializers.SerializerMethodField()
    trophies_count = serializers.SerializerMethodField()

    class Meta:
        model = Club
        fields = [
            'id', 'name', 'logo', 'banner', 'username', 'captain_name', 'manager_name', 'bio',
            'is_public', 'is_verified', 'teams', 'teams_count', 'trophies_count', 'created_at',
        ]

    def get_teams(self, obj):
        return [{'id': t.id, 'name': t.name} for t in obj.teams.all()]

    def get_teams_count(self, obj):
        return obj.teams.count()

    def get_trophies_count(self, obj):
        return get_club_trophy_counts(obj)['trophies_count']


class ClubCreateSerializer(serializers.Serializer):
    """Mirrors auction.serializers.TeamCreateSerializer — creates the login
    account (username/password) alongside the Club record."""
    name = serializers.CharField(max_length=100)
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(write_only=True)
    logo = serializers.ImageField(required=False, allow_null=True)
    banner = serializers.ImageField(required=False, allow_null=True)
    captain_name = serializers.CharField(max_length=100, required=False, allow_blank=True)
    manager_name = serializers.CharField(max_length=100, required=False, allow_blank=True)
    bio = serializers.CharField(required=False, allow_blank=True)
    is_public = serializers.BooleanField(required=False, default=False)
    is_verified = serializers.BooleanField(required=False, default=False)

    def validate_username(self, value):
        if User.objects.filter(username=value).exists():
            raise serializers.ValidationError('Username already taken.')
        return value


class PublicClubListSerializer(serializers.ModelSerializer):
    teams_count = serializers.SerializerMethodField()
    trophies_count = serializers.SerializerMethodField()

    class Meta:
        model = Club
        fields = ['id', 'name', 'logo', 'is_verified', 'teams_count', 'trophies_count']

    def get_counts(self, obj):
        if not hasattr(obj, '_trophy_counts'):
            obj._trophy_counts = get_club_trophy_counts(obj)
        return obj._trophy_counts

    def get_teams_count(self, obj):
        return self.get_counts(obj)['teams_count']

    def get_trophies_count(self, obj):
        return self.get_counts(obj)['trophies_count']


class ClubTeamSerializer(serializers.Serializer):
    """A linked team's own identity, for the roster shown on the club detail page.
    tournaments_played/win_rate are per-team on purpose — see
    clubs.stats.get_club_aggregate_stats for why these aren't averaged at the
    club level."""
    id = serializers.IntegerField()
    name = serializers.CharField()
    logo = serializers.SerializerMethodField()
    primary_color = serializers.CharField()
    captain_username = serializers.CharField()
    tournaments_played = serializers.SerializerMethodField()
    win_rate = serializers.SerializerMethodField()

    def get_logo(self, obj):
        request = self.context.get('request')
        if not obj.logo:
            return None
        return request.build_absolute_uri(obj.logo.url) if request else obj.logo.url

    def _record(self, obj):
        if not hasattr(obj, '_match_record'):
            obj._match_record = get_team_match_record(obj)
        return obj._match_record

    def get_tournaments_played(self, obj):
        return self._record(obj)['tournaments_played']

    def get_win_rate(self, obj):
        return self._record(obj)['win_rate']


class ManagerClubDetailSerializer(serializers.ModelSerializer):
    """Full club profile for the manager's single-club detail page, and reused
    as-is for the club's own self-service portal — same stats/teams shape the
    public page uses, plus manager-only fields (username, is_public,
    is_verified) the public one omits. Trophy history includes hidden ones
    (public_only=False) so both surfaces can show what's toggled off."""
    username = serializers.CharField(source='owner.username', read_only=True)
    stats = serializers.SerializerMethodField()
    trophy_history = serializers.SerializerMethodField()
    teams = serializers.SerializerMethodField()
    players = serializers.SerializerMethodField()

    class Meta:
        model = Club
        fields = [
            'id', 'name', 'logo', 'banner', 'username', 'captain_name', 'manager_name', 'bio',
            'is_public', 'is_verified', 'stats', 'trophy_history', 'teams', 'players', 'created_at',
        ]

    def get_stats(self, obj):
        return get_club_aggregate_stats(obj)

    def get_trophy_history(self, obj):
        return get_club_trophy_history(obj, public_only=False)

    def get_teams(self, obj):
        return ClubTeamSerializer(obj.teams.all(), many=True, context=self.context).data

    def get_players(self, obj):
        return get_club_players(obj)


class PublicClubDetailSerializer(serializers.ModelSerializer):
    stats = serializers.SerializerMethodField()
    trophy_history = serializers.SerializerMethodField()
    teams = serializers.SerializerMethodField()
    players = serializers.SerializerMethodField()

    class Meta:
        model = Club
        fields = [
            'id', 'name', 'logo', 'banner', 'captain_name', 'manager_name', 'bio',
            'is_verified', 'stats', 'trophy_history', 'teams', 'players', 'created_at',
        ]

    def get_stats(self, obj):
        return get_club_aggregate_stats(obj)

    def get_trophy_history(self, obj):
        return get_club_trophy_history(obj, public_only=True)

    def get_teams(self, obj):
        return ClubTeamSerializer(obj.teams.all(), many=True, context=self.context).data

    def get_players(self, obj):
        return get_club_players(obj)
