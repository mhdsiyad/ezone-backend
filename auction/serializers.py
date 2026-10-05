from rest_framework import serializers
from .models import (
    User,
    Team,
    Auction,
    AuctionTeam,
    Player,
    Bid,
    SoldResult,
    FixtureSeason,
    FixtureCompetition,
    FixtureGroup,
    FixtureRosterEntry,
    FixtureMatch,
    FixtureLineup,
    CustomTournament,
    default_quick_bid_increments,
)


class UserSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ['id', 'username', 'first_name', 'last_name', 'role']


class TeamSerializer(serializers.ModelSerializer):
    captain_username = serializers.CharField(read_only=True)
    club_name = serializers.CharField(source='club.name', read_only=True, default=None)

    class Meta:
        model = Team
        fields = [
            'id', 'name', 'logo', 'primary_color', 'captain_username', 'club', 'club_name',
            'is_public', 'created_at',
        ]


class TeamRegistrySerializer(serializers.ModelSerializer):
    """Team plus the competitions and auctions it has taken part in.

    Powers the manager's Teams page, where the point is seeing at a glance where a
    team is actually being used before editing or deleting it.
    """

    captain_username = serializers.CharField(read_only=True)
    fixtures = serializers.SerializerMethodField()
    auctions = serializers.SerializerMethodField()
    players_won = serializers.SerializerMethodField()

    class Meta:
        model = Team
        fields = [
            'id', 'name', 'logo', 'primary_color', 'captain_username', 'is_public', 'created_at',
            'fixtures', 'auctions', 'players_won',
        ]

    def get_fixtures(self, obj):
        return [
            {'id': c.id, 'title': c.title, 'status': c.status}
            for c in obj.fixture_competitions.all()
        ]

    def get_auctions(self, obj):
        # Shadow auctions created behind a fixture are not real auctions anyone
        # attended, so they would only be noise here.
        return [
            {'id': a.id, 'title': a.title, 'status': a.status, 'auction_type': a.auction_type}
            for a in obj.auction_set.filter(is_fixture_only=False)
        ]

    def get_players_won(self, obj):
        return SoldResult.objects.filter(team=obj).count()


class TeamDetailSerializer(TeamRegistrySerializer):
    """TeamRegistrySerializer plus trophy history — powers the manager's
    single-team detail page."""
    club_name = serializers.CharField(source='club.name', read_only=True, default=None)
    trophies = serializers.SerializerMethodField()

    class Meta(TeamRegistrySerializer.Meta):
        fields = TeamRegistrySerializer.Meta.fields + ['club', 'club_name', 'trophies']

    def get_trophies(self, obj):
        history = []
        for c in obj.won_fixture_competitions.filter(status='completed').select_related('season'):
            history.append({
                'competition_id': c.id,
                'title': c.title,
                'season_name': c.season.name if c.season_id else None,
                'placement': 'winner',
                'created_at': c.created_at.isoformat(),
            })
        for c in obj.runner_up_fixture_competitions.filter(status='completed').select_related('season'):
            history.append({
                'competition_id': c.id,
                'title': c.title,
                'season_name': c.season.name if c.season_id else None,
                'placement': 'runner_up',
                'created_at': c.created_at.isoformat(),
            })
        history.sort(key=lambda h: h['created_at'], reverse=True)
        return history


class TeamCreateSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    username = serializers.CharField(max_length=150)
    password = serializers.CharField(write_only=True)
    logo = serializers.ImageField(required=False, allow_null=True)
    primary_color = serializers.CharField(max_length=7, required=False)

    def validate_username(self, value):
        if User.objects.filter(username=value).exists():
            raise serializers.ValidationError('Username already taken.')
        return value


class AuctioneerSerializer(serializers.ModelSerializer):
    """A login-only account a manager grants pause/resume access to specific
    auctions — nothing else. `auction_ids` drives the assignment checkboxes on
    the manager's Auctioneers page.
    """
    auction_ids = serializers.SerializerMethodField()

    class Meta:
        model = User
        fields = ['id', 'username', 'is_active', 'date_joined', 'auction_ids']

    def get_auction_ids(self, obj):
        return list(obj.auctioneer_auctions.values_list('id', flat=True))


class PlayerSerializer(serializers.ModelSerializer):
    stats = serializers.SerializerMethodField()

    class Meta:
        model = Player
        fields = ['id', 'name', 'level', 'position', 'card_image_url',
                  'base_price', 'stats', 'sold', 'skipped', 'order']

    def get_stats(self, obj):
        return {'win': obj.wins, 'lose': obj.losses, 'goals': obj.goals}


class BidSerializer(serializers.ModelSerializer):
    team_id = serializers.IntegerField(source='team.id', read_only=True)
    team_name = serializers.CharField(source='team.name', read_only=True)
    timestamp = serializers.DateTimeField(read_only=True)

    class Meta:
        model = Bid
        fields = ['id', 'team_id', 'team_name', 'amount', 'timestamp']


class AuctionTeamSerializer(serializers.ModelSerializer):
    id = serializers.IntegerField(source='team.id')
    name = serializers.CharField(source='team.name')
    logo = serializers.ImageField(source='team.logo', read_only=True)
    primary_color = serializers.CharField(source='team.primary_color', read_only=True)
    captain_username = serializers.CharField(source='team.captain_username', read_only=True)
    club = serializers.IntegerField(source='team.club_id', read_only=True, default=None)
    club_name = serializers.CharField(source='team.club.name', read_only=True, default=None)
    players_won = serializers.SerializerMethodField()

    class Meta:
        model = AuctionTeam
        fields = [
            'id', 'name', 'logo', 'primary_color', 'captain_username', 'club', 'club_name',
            'balance', 'max_players', 'players_won',
        ]

    def get_players_won(self, obj):
        results = SoldResult.objects.filter(
            auction=obj.auction, team=obj.team
        ).select_related('player')
        return [
            {
                'id': r.player.id,
                'name': r.player.name,
                'level': r.player.level,
                'position': r.player.position,
                'sold_price': r.sold_price,
                'sold_at': r.sold_at.isoformat() if r.sold_at else None,
            }
            for r in results
        ]


class SoldResultSerializer(serializers.ModelSerializer):
    player = PlayerSerializer(read_only=True)
    team_id = serializers.IntegerField(source='team.id', read_only=True)
    team_name = serializers.CharField(source='team.name', read_only=True)

    class Meta:
        model = SoldResult
        fields = ['id', 'player', 'team_id', 'team_name', 'sold_price', 'sold_at']


class FixtureTeamPlayerSerializer(serializers.ModelSerializer):
    sold_price = serializers.SerializerMethodField()

    class Meta:
        model = Player
        fields = ['id', 'name', 'level', 'sold_price']

    def get_sold_price(self, obj):
        result = getattr(obj, '_fixture_sold_result', None)
        return result.sold_price if result else None


class FixtureSeasonSerializer(serializers.ModelSerializer):
    class Meta:
        model = FixtureSeason
        fields = ['id', 'name', 'is_active', 'created_at']


class FixtureRosterEntrySerializer(serializers.ModelSerializer):
    team_name = serializers.CharField(source='team.name', read_only=True)
    player_level = serializers.CharField(source='player.level', read_only=True)
    profile_player_id = serializers.CharField(source='profile.player_id', read_only=True)
    profile_name = serializers.CharField(source='profile.name', read_only=True)

    class Meta:
        model = FixtureRosterEntry
        fields = [
            'id', 'team', 'team_name', 'player', 'player_level',
            'profile', 'profile_player_id', 'profile_name',
            'name', 'is_custom', 'is_active', 'created_at'
        ]


class FixtureLineupSerializer(serializers.ModelSerializer):
    home_player_name = serializers.CharField(source='home_player.name', read_only=True)
    away_player_name = serializers.CharField(source='away_player.name', read_only=True)
    home_roster_entry_name = serializers.CharField(source='home_roster_entry.name', read_only=True)
    away_roster_entry_name = serializers.CharField(source='away_roster_entry.name', read_only=True)

    class Meta:
        model = FixtureLineup
        fields = [
            'id', 'home_player', 'home_player_name', 'home_roster_entry',
            'home_roster_entry_name', 'away_player', 'away_player_name',
            'away_roster_entry', 'away_roster_entry_name', 'home_goals',
            'away_goals', 'penalty_shootout', 'home_penalty', 'away_penalty',
            'order'
        ]


class FixtureMatchSerializer(serializers.ModelSerializer):
    home_team_name = serializers.CharField(source='home_team.name', read_only=True)
    away_team_name = serializers.CharField(source='away_team.name', read_only=True)
    home_team_logo = serializers.ImageField(source='home_team.logo', read_only=True)
    away_team_logo = serializers.ImageField(source='away_team.logo', read_only=True)
    group_name = serializers.CharField(source='group.name', read_only=True)
    lineups = FixtureLineupSerializer(many=True, read_only=True)

    class Meta:
        model = FixtureMatch
        fields = [
            'id', 'home_team', 'home_team_name', 'home_team_logo',
            'away_team', 'away_team_name', 'away_team_logo',
            'group', 'group_name',
            'stage', 'match_day', 'order', 'status',
            'home_score', 'away_score', 'played_at', 'lineups'
        ]


class FixtureGroupSerializer(serializers.ModelSerializer):
    teams = TeamSerializer(many=True, read_only=True)

    class Meta:
        model = FixtureGroup
        fields = ['id', 'name', 'order', 'teams']


class FixtureCompetitionListSerializer(serializers.ModelSerializer):
    teams_count = serializers.SerializerMethodField()
    matches_count = serializers.SerializerMethodField()
    season_name = serializers.CharField(source='season.name', read_only=True)
    auction_title = serializers.CharField(source='auction.title', read_only=True)

    status = serializers.CharField() # ensure it shows the model value
    completion_percentage = serializers.SerializerMethodField()
    winner_name = serializers.CharField(source='winner.name', read_only=True)
    runner_up_name = serializers.CharField(source='runner_up.name', read_only=True)

    class Meta:
        model = FixtureCompetition
        fields = [
            'id', 'title', 'format_type', 'season', 'season_name', 'auction', 'auction_title',
            'match_type', 'matches_per_pair', 'match_days',
            'semifinal_qualifiers', 'teams_per_group_advance', 'teams_count', 'matches_count',
            'status', 'completion_percentage', 'winner', 'winner_name', 'runner_up', 'runner_up_name',
            'is_default', 'created_at'
        ]

    def get_completion_percentage(self, obj):
        total = obj.matches.count()
        if total == 0:
            return 0
        completed = obj.matches.filter(status='completed').count()
        return int(round((completed / float(total)) * 100))

    def get_teams_count(self, obj):
        return obj.teams.count()

    def get_matches_count(self, obj):
        return obj.matches.count()


class FixtureCompetitionDetailSerializer(serializers.ModelSerializer):
    teams = serializers.SerializerMethodField()
    season_name = serializers.CharField(source='season.name', read_only=True)
    auction_title = serializers.CharField(source='auction.title', read_only=True)
    roster_entries = FixtureRosterEntrySerializer(many=True, read_only=True)
    matches = FixtureMatchSerializer(many=True, read_only=True)
    groups = FixtureGroupSerializer(many=True, read_only=True)
    group_tables = serializers.SerializerMethodField()
    table = serializers.SerializerMethodField()
    goal_stats = serializers.SerializerMethodField()
    defence_stats = serializers.SerializerMethodField()
    best_player_stats = serializers.SerializerMethodField()
    defence_stats_meta = serializers.SerializerMethodField()

    status = serializers.CharField()
    completion_percentage = serializers.SerializerMethodField()
    winner_name = serializers.CharField(source='winner.name', read_only=True)
    runner_up_name = serializers.CharField(source='runner_up.name', read_only=True)

    class Meta:
        model = FixtureCompetition
        fields = [
            'id', 'title', 'format_type', 'season', 'season_name', 'auction', 'auction_title',
            'match_type', 'matches_per_pair', 'match_days',
            'semifinal_qualifiers', 'teams_per_group_advance', 'teams', 'roster_entries', 'matches',
            'groups', 'group_tables',
            'status', 'completion_percentage', 'winner', 'winner_name', 'runner_up', 'runner_up_name',
            'is_default', 'table', 'goal_stats', 'defence_stats', 'best_player_stats',
            'defence_stats_meta', 'created_at',
            'winner_trophy', 'winner_trophy_hidden', 'runner_up_trophy',
            'most_goals_trophy', 'best_defence_trophy', 'best_player_trophy',
        ]

    def get_completion_percentage(self, obj):
        total = obj.matches.count()
        if total == 0:
            return 0
        completed = obj.matches.filter(status='completed').count()
        return int(round((completed / float(total)) * 100))

    def get_table(self, obj):
        return self.context.get('table', [])

    def get_group_tables(self, obj):
        return self.context.get('group_tables', [])

    def get_teams(self, obj):
        auction_teams = AuctionTeam.objects.filter(
            auction=obj.auction,
            team__in=obj.teams.all()
        ).select_related('team')
        return AuctionTeamSerializer(auction_teams, many=True).data

    def get_goal_stats(self, obj):
        return self.context.get('goal_stats', [])

    def get_defence_stats(self, obj):
        return self.context.get('defence_stats', [])

    def get_best_player_stats(self, obj):
        return self.context.get('best_player_stats', [])

    def get_defence_stats_meta(self, obj):
        return self.context.get('defence_stats_meta', {})


class FixtureCompetitionCreateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    season = serializers.IntegerField(required=False, allow_null=True)
    match_type = serializers.ChoiceField(choices=FixtureCompetition.MATCH_TYPE_CHOICES)
    format_type = serializers.ChoiceField(
        choices=FixtureCompetition.FORMAT_TYPE_CHOICES, default='ezone_custom'
    )
    team_ids = serializers.ListField(child=serializers.IntegerField(), min_length=2)
    matches_per_pair = serializers.IntegerField(min_value=1, max_value=10, default=1)
    match_days = serializers.IntegerField(min_value=1, max_value=60, default=1)
    semifinal_qualifiers = serializers.IntegerField(min_value=2, max_value=16, default=4)
    group_count = serializers.IntegerField(min_value=2, max_value=16, required=False, allow_null=True)
    teams_per_group_advance = serializers.IntegerField(min_value=1, max_value=8, default=2)
    winner_trophy = serializers.IntegerField(required=False, allow_null=True)
    runner_up_trophy = serializers.IntegerField(required=False, allow_null=True)
    most_goals_trophy = serializers.IntegerField(required=False, allow_null=True)
    best_defence_trophy = serializers.IntegerField(required=False, allow_null=True)
    best_player_trophy = serializers.IntegerField(required=False, allow_null=True)


class QuickTeamSerializer(serializers.Serializer):
    name = serializers.CharField(max_length=100)
    captain = serializers.CharField(max_length=150, required=False, allow_blank=True)
    color = serializers.RegexField(
        r'^#[0-9a-fA-F]{6}$', required=False, allow_blank=True,
        error_messages={'invalid': 'Color must be a hex value like #1F3322.'},
    )


class FixtureCompetitionQuickCreateSerializer(serializers.Serializer):
    """Like FixtureCompetitionCreateSerializer, but for tournaments set up without
    a pre-existing auction — teams are entered by name/captain right here instead
    of picked from an auction's roster via team_ids."""
    title = serializers.CharField(max_length=200)
    season = serializers.IntegerField(required=False, allow_null=True)
    match_type = serializers.ChoiceField(choices=FixtureCompetition.MATCH_TYPE_CHOICES)
    format_type = serializers.ChoiceField(
        choices=FixtureCompetition.FORMAT_TYPE_CHOICES, default='ezone_custom'
    )
    teams = QuickTeamSerializer(many=True)
    matches_per_pair = serializers.IntegerField(min_value=1, max_value=10, default=1)
    match_days = serializers.IntegerField(min_value=1, max_value=60, default=1)
    semifinal_qualifiers = serializers.IntegerField(min_value=2, max_value=16, default=4)
    group_count = serializers.IntegerField(min_value=2, max_value=16, required=False, allow_null=True)
    teams_per_group_advance = serializers.IntegerField(min_value=1, max_value=8, default=2)
    winner_trophy = serializers.IntegerField(required=False, allow_null=True)
    runner_up_trophy = serializers.IntegerField(required=False, allow_null=True)
    most_goals_trophy = serializers.IntegerField(required=False, allow_null=True)
    best_defence_trophy = serializers.IntegerField(required=False, allow_null=True)
    best_player_trophy = serializers.IntegerField(required=False, allow_null=True)

    def validate_teams(self, value):
        if len(value) < 2:
            raise serializers.ValidationError('At least 2 teams are required.')
        names = [t['name'].strip().lower() for t in value]
        if len(names) != len(set(names)):
            raise serializers.ValidationError('Team names must be unique.')
        return value

class CustomTournamentSerializer(serializers.ModelSerializer):
    class Meta:
        model = CustomTournament
        fields = [
            'id', 'title', 'format_type', 'status', 'completion_percentage',
            'winner_name', 'runner_up_name', 'manager', 'created_at',
            'winner_banner_image', 'runner_up_logo', 'winner_description_1',
            'winner_description_2', 'winner_quote', 'champions_squad'
        ]
        read_only_fields = ['manager', 'created_at']

class FixtureCompetitionStatusUpdateSerializer(serializers.ModelSerializer):
    class Meta:
        model = FixtureCompetition
        fields = [
            'status', 'format_type', 'winner', 'runner_up', 'is_default',
            'winner_trophy', 'runner_up_trophy', 'most_goals_trophy', 'best_defence_trophy', 'best_player_trophy',
        ]

class AuctionListSerializer(serializers.ModelSerializer):
    total_teams = serializers.SerializerMethodField()

    class Meta:
        model = Auction
        fields = ['id', 'title', 'auction_type', 'status', 'total_teams', 'time_limit',
                  'base_balance', 'max_players_per_team', 'price_decrement',
                  'price_lock_enabled', 'custom_bid_disabled', 'quick_bid_increments',
                  'is_fixture_only', 'is_public', 'auto_advance_enabled', 'auto_count_enabled', 'created_at']

    def get_total_teams(self, obj):
        return obj.teams.count()


class AuctionDetailSerializer(serializers.ModelSerializer):
    teams = serializers.SerializerMethodField()
    current_player = PlayerSerializer(read_only=True)
    highest_bid = serializers.SerializerMethodField()
    recent_bids = serializers.SerializerMethodField()
    total_players = serializers.SerializerMethodField()
    sold_players = serializers.SerializerMethodField()

    class Meta:
        model = Auction
        fields = [
            'id', 'title', 'auction_type', 'status', 'time_limit', 'base_balance',
            'max_players_per_team', 'price_decrement', 'price_lock_enabled',
            'custom_bid_disabled', 'quick_bid_increments', 'current_timer', 'current_player',
            'teams', 'highest_bid', 'recent_bids', 'is_public', 'auto_advance_enabled', 'auto_count_enabled',
            'total_players', 'sold_players', 'created_at'
        ]

    def get_teams(self, obj):
        auction_teams = AuctionTeam.objects.filter(auction=obj).select_related('team')
        return AuctionTeamSerializer(auction_teams, many=True).data

    def get_highest_bid(self, obj):
        if not obj.current_player:
            return None
        bid = Bid.objects.filter(
            auction=obj, player=obj.current_player
        ).order_by('-amount').first()
        if bid:
            return BidSerializer(bid).data
        return None

    def get_recent_bids(self, obj):
        bids = Bid.objects.filter(auction=obj).select_related('team')[:20]
        return BidSerializer(bids, many=True).data

    def get_total_players(self, obj):
        return obj.players.count()

    def get_sold_players(self, obj):
        return obj.players.filter(sold=True).count()


class AuctionCreateSerializer(serializers.Serializer):
    title = serializers.CharField(max_length=200)
    auction_type = serializers.ChoiceField(
        choices=Auction.AUCTION_TYPE_CHOICES, default='ezone'
    )
    base_balance = serializers.IntegerField(default=10000)
    max_players_per_team = serializers.IntegerField(default=15)
    time_limit = serializers.IntegerField(default=60)
    price_decrement = serializers.IntegerField(default=5, min_value=0)
    price_lock_enabled = serializers.BooleanField(default=False)
    custom_bid_disabled = serializers.BooleanField(default=False)
    auto_advance_enabled = serializers.BooleanField(default=True)
    auto_count_enabled = serializers.BooleanField(default=False)
    quick_bid_increments = serializers.ListField(
        child=serializers.IntegerField(min_value=1), required=False,
        default=default_quick_bid_increments, min_length=1, max_length=6,
    )
    team_ids = serializers.ListField(child=serializers.IntegerField(), min_length=1)
    # Optional per-team overrides: [{team_id, balance?, max_players?}]. Anything
    # omitted falls back to the auction-wide base_balance / max_players_per_team.
    team_overrides = serializers.ListField(
        child=serializers.DictField(), required=False, default=list
    )

    def validate_quick_bid_increments(self, value):
        # De-dupe and sort ascending so the buttons render smallest-to-largest
        # regardless of the order the manager typed them in.
        return sorted(set(value))
