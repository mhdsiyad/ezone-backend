from django.db import models

from auction.models import SoftDeleteModel


class Club(SoftDeleteModel):
    owner = models.OneToOneField(
        'auction.User', on_delete=models.CASCADE, related_name='owned_club'
    )
    name = models.CharField(max_length=100)
    logo = models.ImageField(upload_to='club_logos/', null=True, blank=True)
    banner = models.ImageField(upload_to='club_banners/', null=True, blank=True)
    # Free-text — the club's own real-world leadership, distinct from each
    # Team's own captain_username which stays untouched per-tournament.
    captain_name = models.CharField(max_length=100, blank=True, default='')
    manager_name = models.CharField(max_length=100, blank=True, default='')
    bio = models.TextField(blank=True, default='')
    # Defaults to hidden — same reasoning as Team.is_public.
    is_public = models.BooleanField(default=False)
    # The "blue tick" — granted by eZone, never auto-computed from trophies/performance.
    is_verified = models.BooleanField(default=False)
    created_by = models.ForeignKey(
        'auction.User', on_delete=models.CASCADE, related_name='created_clubs'
    )
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.name


class Trophy(models.Model):
    """A reusable trophy design — the "shelf" a manager builds up once and then
    awards (via FixtureCompetition.winner_trophy, or one of the individual-award
    trophy fields) to whichever team or player wins a given
    tournament. Not tied to a single competition or club."""
    created_by = models.ForeignKey(
        'auction.User', on_delete=models.CASCADE, related_name='created_trophies'
    )
    title = models.CharField(max_length=200)
    description = models.TextField(blank=True, default='')
    photo = models.ImageField(upload_to='trophies/', null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return self.title
