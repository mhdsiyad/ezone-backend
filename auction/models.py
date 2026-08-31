import uuid
from django.contrib.auth.models import AbstractUser
from django.db import models
from django.utils import timezone


def generate_auction_id():
    return 'EZN-' + str(uuid.uuid4())[:6].upper()


def default_quick_bid_increments():
    return [5, 10, 25]


class AliveManager(models.Manager):
    """Default manager that hides soft-deleted rows.

    Being the *default* manager is the point: every serializer, view and related
    lookup (`competition.matches.all()`, ...) goes through it, so a deleted record
    disappears from the API without every call site having to remember to filter.
    """

    def get_queryset(self):
        return super().get_queryset().filter(is_deleted=False)


class SoftDeleteModel(models.Model):
    """Deleting a tournament by accident used to be unrecoverable, so the destructive
    endpoints flag rows instead of removing them. Deleted rows stay in the database
    and remain visible (and restorable) in the Django admin via `all_objects`.
    """

    is_deleted = models.BooleanField(
        default=False, db_index=True,
        help_text='Hidden from the app but kept in the database. Untick to restore.'
    )
    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = AliveManager()
    all_objects = models.Manager()

    class Meta:
        abstract = True
        # Cascades and FK checks must still see deleted rows, otherwise saving a
        # child of a deleted parent blows up with a spurious integrity error.
        base_manager_name = 'all_objects'

    def soft_delete(self):
        if self.is_deleted:
            return
        self.is_deleted = True
        self.deleted_at = timezone.now()
        self.save(update_fields=['is_deleted', 'deleted_at'])

    def restore(self):
        self.is_deleted = False
        self.deleted_at = None
        self.save(update_fields=['is_deleted', 'deleted_at'])


class User(AbstractUser):
    ROLE_CHOICES = [
        ('manager', 'Manager'), ('captain', 'Captain'), ('auctioneer', 'Auctioneer'), ('club', 'Club'),
    ]
    role = models.CharField(max_length=20, choices=ROLE_CHOICES, default='captain')
    # Which manager created this account — used for auctioneer accounts, whose
    # visibility and assignable auctions are scoped to the manager who made them
    # (mirrors how Team already scopes captains, but Team's link is a plain
    # username string rather than a real relation, so auctioneer gets a proper FK).
    created_by = models.ForeignKey(
        'self', null=True, blank=True, on_delete=models.CASCADE, related_name='created_accounts'
    )

    def __str__(self):
        return f"{self.username} ({self.role})"


class Team(SoftDeleteModel):
    name = models.CharField(max_length=100)
    logo = models.ImageField(upload_to='team_logos/', null=True, blank=True)
    primary_color = models.CharField(max_length=7, default='#1F3322')
    captain_username = models.CharField(max_length=150, blank=True, default='')
    created_by = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='created_teams'
    )
    # A team keeps its own name/captain per tournament — this only tags which
    # Club (if any) its results should roll up to. Null means "individual team".
    club = models.ForeignKey(
        'clubs.Club', null=True, blank=True, on_delete=models.SET_NULL, related_name='teams'
    )
    # Defaults to hidden — the public site only lists teams a manager has
    # explicitly opted in, so test/duplicate rows created during setup don't
    # clutter the public Clubs page.
    is_public = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class Auction(SoftDeleteModel):
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('active', 'Active'),
        ('paused', 'Paused'),
        ('ended', 'Ended'),
    ]

    AUCTION_TYPE_CHOICES = [
        ('ezone', 'eZone Auction'),
        ('live', 'Live Auction'),
    ]

    id = models.CharField(
        max_length=20, primary_key=True,
        default=generate_auction_id
    )
    title = models.CharField(max_length=200)
    auction_type = models.CharField(
        max_length=20, choices=AUCTION_TYPE_CHOICES, default='ezone',
        help_text='A Live Auction shows the uploaded participant card artwork instead of the stat-based player card.'
    )
    manager = models.ForeignKey(
        User, on_delete=models.CASCADE, related_name='managed_auctions'
    )
    teams = models.ManyToManyField(Team, through='AuctionTeam', blank=True)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    base_balance = models.PositiveIntegerField(default=10000)
    max_players_per_team = models.PositiveIntegerField(default=15)
    time_limit = models.PositiveIntegerField(default=60)
    price_decrement = models.PositiveIntegerField(
        default=5,
        help_text='Amount subtracted from a player\'s base price each time they go unsold/skipped.'
    )
    price_lock_enabled = models.BooleanField(
        default=False,
        help_text='When on, a team cannot bid more than what leaves enough balance to still afford its remaining required roster slots.'
    )
    custom_bid_disabled = models.BooleanField(
        default=False,
        help_text='When on, captains can only use the quick-bid buttons — the free-type bid amount input is hidden.'
    )
    quick_bid_increments = models.JSONField(
        default=default_quick_bid_increments,
        help_text='Dollar amounts for the captain quick-bid buttons, e.g. [5, 10, 25, 50]. One button is rendered per value.'
    )
    is_fixture_only = models.BooleanField(
        default=False,
        help_text='Auto-created container for teams entered directly at fixture-creation time (no live auction ever runs). Hidden from the manager\'s auctions dashboard.'
    )
    is_public = models.BooleanField(
        default=False,
        help_text='When on, spectators can find and watch this auction on the public Live Auctions page. Off by default — the manager must opt in.'
    )
    auto_advance_enabled = models.BooleanField(
        default=True,
        help_text='When on, the next player automatically loads onto the block once the current one is sold/unsold. When off, the manager must click Next Player manually.'
    )
    auto_count_enabled = models.BooleanField(
        default=False,
        help_text='When on, the 3-2-1 countdown starts automatically when the timer hits 0 with bids present. When off, the manager must click Count manually.'
    )
    auctioneers = models.ManyToManyField(
        User, blank=True, related_name='auctioneer_auctions',
        limit_choices_to={'role': 'auctioneer'},
        help_text='Auctioneer accounts allowed to watch this auction and pause/resume the timer — no other controls.'
    )
    current_player = models.ForeignKey(
        'Player', null=True, blank=True,
        on_delete=models.SET_NULL, related_name='current_in_auction'
    )
    current_timer = models.IntegerField(default=0)
    created_at = models.DateTimeField(auto_now_add=True)
    started_at = models.DateTimeField(null=True, blank=True)
    ended_at = models.DateTimeField(null=True, blank=True)

    def __str__(self):
        return self.title


class AuctionTeam(models.Model):
    """Through model carrying per-auction team state (balance, etc.)"""
    auction = models.ForeignKey(Auction, on_delete=models.CASCADE)
    team = models.ForeignKey(Team, on_delete=models.CASCADE)
    balance = models.PositiveIntegerField()
    max_players = models.PositiveIntegerField(
        null=True, blank=True,
        help_text="Overrides the auction's max players for this team only. "
                  "Leave blank to use the auction default."
    )

    class Meta:
        unique_together = ('auction', 'team')

    @property
    def roster_limit(self):
        """Per-team squad size, falling back to the auction-wide setting."""
        return self.max_players or self.auction.max_players_per_team

    def __str__(self):
        return f"{self.team.name} in {self.auction.title}"


class Player(models.Model):
    LEVEL_CHOICES = [
        ('bigtime', 'Bigtime'),
        ('epic', 'Epic'),
        ('showtime', 'Showtime'),
        ('highlight', 'Highlight'),
        ('base', 'Base'),
    ]

    auction = models.ForeignKey(
        Auction, on_delete=models.CASCADE, related_name='players'
    )
    name = models.CharField(max_length=100)
    level = models.CharField(max_length=20, choices=LEVEL_CHOICES, default='base')
    position = models.CharField(
        max_length=10, blank=True, default='',
        help_text='Playing position (CF, GK, CB...), shown on the Live Auction card.'
    )
    card_image_url = models.URLField(
        max_length=500, blank=True, default='',
        help_text='Direct image URL for the participant card artwork, normalised on import.'
    )
    base_price = models.PositiveIntegerField(default=50)
    wins = models.PositiveIntegerField(default=0)
    losses = models.PositiveIntegerField(default=0)
    goals = models.PositiveIntegerField(default=0)
    sold = models.BooleanField(default=False)
    skipped = models.BooleanField(default=False)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['order']

    def __str__(self):
        return f"{self.name} ({self.level})"


class Bid(models.Model):
    auction = models.ForeignKey(
        Auction, on_delete=models.CASCADE, related_name='bids'
    )
    player = models.ForeignKey(
        Player, on_delete=models.CASCADE, related_name='bids'
    )
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name='bids')
    amount = models.PositiveIntegerField()
    timestamp = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-timestamp']

    def __str__(self):
        return f"{self.team.name} bid ${self.amount} on {self.player.name}"


class SoldResult(models.Model):
    auction = models.ForeignKey(
        Auction, on_delete=models.CASCADE, related_name='results'
    )
    player = models.ForeignKey(Player, on_delete=models.CASCADE)
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name='won_players')
    sold_price = models.PositiveIntegerField()
    sold_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.player.name} → {self.team.name} @ ${self.sold_price}"


class FixtureSeason(SoftDeleteModel):
    name = models.CharField(max_length=120, unique=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(SoftDeleteModel.Meta):
        ordering = ['-created_at']

    def __str__(self):
        return self.name


class FixtureCompetition(SoftDeleteModel):
    MATCH_TYPE_CHOICES = [
        ('single', 'Single Player Matches'),
        ('team', 'Team Tournament'),
    ]

    FORMAT_TYPE_CHOICES = [
        ('ezone_custom', 'League'),
        ('top4_semi',    'Top 4 Semi Finals'),
        ('top2_final',   'Top 2 Direct Final'),
        ('knockout',     'Knockout Bracket'),
        ('group_stage',  'Group Stage'),
        ('super_cup',    'Super Cup'),
    ]

    STATUS_CHOICES = [
        ('upcoming', 'Upcoming'),
        ('ongoing', 'Ongoing'),
        ('completed', 'Completed'),
    ]

    auction = models.ForeignKey(
        Auction, on_delete=models.CASCADE, related_name='fixture_competitions'
    )
    season = models.ForeignKey(
        FixtureSeason, null=True, blank=True,
        on_delete=models.SET_NULL, related_name='competitions'
    )
    title = models.CharField(max_length=200)
    match_type = models.CharField(max_length=20, choices=MATCH_TYPE_CHOICES)
    format_type = models.CharField(max_length=100, blank=True, default='League')
    teams = models.ManyToManyField(Team, related_name='fixture_competitions', blank=True)
    matches_per_pair = models.PositiveIntegerField(default=1)
    match_days = models.PositiveIntegerField(default=1)
    semifinal_qualifiers = models.PositiveIntegerField(default=4)
    teams_per_group_advance = models.PositiveIntegerField(default=2)
    is_default = models.BooleanField(default=False)
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default='upcoming'
    )
    completion_percentage = models.PositiveIntegerField(default=0)
    winner = models.ForeignKey(
        Team, null=True, blank=True, on_delete=models.SET_NULL, related_name='won_fixture_competitions'
    )
    runner_up = models.ForeignKey(
        Team, null=True, blank=True, on_delete=models.SET_NULL, related_name='runner_up_fixture_competitions'
    )
    # Trophy configuration — which shelf trophy design is on offer for each
    # category in this tournament. Settable at creation or any time after (the
    # actual winner of a category is worked out separately, once results are
    # in — this just decides which physical cup represents it). winner_trophy
    # is the team trophy shown on the winning club's profile;
    # winner_trophy_hidden is whether the club itself is currently choosing to
    # show it there (its own self-service toggle). The other three back the
    # Golden Boot / Glove / Ball individual player awards.
    winner_trophy = models.ForeignKey(
        'clubs.Trophy', null=True, blank=True, on_delete=models.SET_NULL, related_name='won_competitions'
    )
    winner_trophy_hidden = models.BooleanField(default=False)
    # Optional — not every tournament awards a physical runner-up trophy.
    runner_up_trophy = models.ForeignKey(
        'clubs.Trophy', null=True, blank=True, on_delete=models.SET_NULL, related_name='runner_up_competitions'
    )
    runner_up_trophy_hidden = models.BooleanField(default=False)
    most_goals_trophy = models.ForeignKey(
        'clubs.Trophy', null=True, blank=True, on_delete=models.SET_NULL, related_name='most_goals_competitions'
    )
    best_defence_trophy = models.ForeignKey(
        'clubs.Trophy', null=True, blank=True, on_delete=models.SET_NULL, related_name='best_defence_competitions'
    )
    best_player_trophy = models.ForeignKey(
        'clubs.Trophy', null=True, blank=True, on_delete=models.SET_NULL, related_name='best_player_competitions'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(SoftDeleteModel.Meta):
        ordering = ['-created_at']

    def __str__(self):
        return self.title


class FixtureGroup(models.Model):
    competition = models.ForeignKey(
        FixtureCompetition, on_delete=models.CASCADE, related_name='groups'
    )
    name = models.CharField(max_length=50)
    order = models.PositiveIntegerField(default=0)
    teams = models.ManyToManyField(Team, related_name='fixture_groups', blank=True)

    class Meta:
        ordering = ['order', 'id']

    def __str__(self):
        return f"{self.name} ({self.competition.title})"


class CustomTournament(SoftDeleteModel):
    title = models.CharField(max_length=200)
    format_type = models.CharField(max_length=100, blank=True, null=True)
    status = models.CharField(
        max_length=20, choices=FixtureCompetition.STATUS_CHOICES, default='upcoming'
    )
    completion_percentage = models.PositiveIntegerField(default=0)
    winner_name = models.CharField(max_length=200, blank=True, null=True)
    runner_up_name = models.CharField(max_length=200, blank=True, null=True)
    manager = models.ForeignKey(User, on_delete=models.CASCADE, related_name='custom_tournaments')
    created_at = models.DateTimeField(auto_now_add=True)

    winner_banner_image = models.ImageField(upload_to='custom_tournaments/banners/', null=True, blank=True)
    runner_up_logo = models.ImageField(upload_to='custom_tournaments/logos/', null=True, blank=True)
    winner_description_1 = models.TextField(blank=True, null=True)
    winner_description_2 = models.TextField(blank=True, null=True)
    winner_quote = models.TextField(blank=True, null=True)
    champions_squad = models.JSONField(default=list, blank=True)

    class Meta(SoftDeleteModel.Meta):
        ordering = ['-created_at']

    def __str__(self):
        return self.title


class FixtureRosterEntry(SoftDeleteModel):
    competition = models.ForeignKey(
        FixtureCompetition, on_delete=models.CASCADE, related_name='roster_entries'
    )
    team = models.ForeignKey(Team, on_delete=models.CASCADE, related_name='fixture_roster_entries')
    player = models.ForeignKey(
        Player, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='fixture_roster_entries'
    )
    profile = models.ForeignKey(
        'players.PlayerProfile', null=True, blank=True, on_delete=models.SET_NULL,
        related_name='roster_entries'
    )
    name = models.CharField(max_length=100)
    is_custom = models.BooleanField(default=False)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(SoftDeleteModel.Meta):
        ordering = ['team__name', 'name']
        unique_together = ('competition', 'team', 'name')

    def __str__(self):
        return f"{self.name} - {self.team.name}"


class FixtureMatch(SoftDeleteModel):
    STAGE_CHOICES = [
        ('league', 'League'),
        ('round_of_32', 'Round of 32'),
        ('round_of_16', 'Round of 16'),
        ('quarter', 'Quarter Final'),
        ('semi', 'Semi Final'),
        ('qualifier1', 'Qualifier 1'),
        ('eliminator', 'Eliminator'),
        ('qualifier2', 'Qualifier 2'),
        ('final', 'Final'),
    ]
    STATUS_CHOICES = [
        ('upcoming', 'Upcoming'),
        ('completed', 'Completed'),
    ]

    competition = models.ForeignKey(
        FixtureCompetition, on_delete=models.CASCADE, related_name='matches'
    )
    group = models.ForeignKey(
        FixtureGroup, null=True, blank=True, on_delete=models.SET_NULL, related_name='matches'
    )
    home_team = models.ForeignKey(
        Team, on_delete=models.CASCADE, related_name='home_fixture_matches'
    )
    away_team = models.ForeignKey(
        Team, on_delete=models.CASCADE, related_name='away_fixture_matches'
    )
    stage = models.CharField(max_length=20, choices=STAGE_CHOICES, default='league')
    match_day = models.PositiveIntegerField(default=1)
    order = models.PositiveIntegerField(default=0)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='upcoming')
    home_score = models.PositiveIntegerField(default=0)
    away_score = models.PositiveIntegerField(default=0)
    played_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta(SoftDeleteModel.Meta):
        ordering = ['match_day', 'order', 'id']

    def __str__(self):
        return f"{self.home_team.name} vs {self.away_team.name}"


class FixtureLineup(models.Model):
    match = models.ForeignKey(
        FixtureMatch, on_delete=models.CASCADE, related_name='lineups'
    )
    home_player = models.ForeignKey(
        Player, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='home_fixture_lineups'
    )
    away_player = models.ForeignKey(
        Player, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='away_fixture_lineups'
    )
    home_roster_entry = models.ForeignKey(
        FixtureRosterEntry, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='home_fixture_lineups'
    )
    away_roster_entry = models.ForeignKey(
        FixtureRosterEntry, null=True, blank=True, on_delete=models.SET_NULL,
        related_name='away_fixture_lineups'
    )
    home_goals = models.PositiveIntegerField(default=0)
    away_goals = models.PositiveIntegerField(default=0)
    penalty_shootout = models.BooleanField(
        default=False,
        help_text='This player set finished level and was decided by a penalty shootout.'
    )
    home_penalty = models.PositiveIntegerField(default=0)
    away_penalty = models.PositiveIntegerField(default=0)
    order = models.PositiveIntegerField(default=0)

    class Meta:
        ordering = ['order', 'id']

    @property
    def winner_side(self):
        """'home', 'away', or None — the shootout settles a level set."""
        if self.home_goals != self.away_goals:
            return 'home' if self.home_goals > self.away_goals else 'away'
        if self.penalty_shootout and self.home_penalty != self.away_penalty:
            return 'home' if self.home_penalty > self.away_penalty else 'away'
        return None

    def __str__(self):
        home = self.home_player.name if self.home_player else 'TBD'
        away = self.away_player.name if self.away_player else 'TBD'
        return f"{home} vs {away}"
