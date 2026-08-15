from django.db.models import Q
from rest_framework import generics, status
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView

from auction.models import FixtureCompetition, Team, User
from auction.permissions import IsClubPermission, IsManagerPermission
from auction.serializers import TeamSerializer

from .models import Club, Trophy
from .serializers import (
    ClubCreateSerializer,
    ClubSerializer,
    ManagerClubDetailSerializer,
    PublicClubDetailSerializer,
    PublicClubListSerializer,
    TrophySerializer,
)


# ── Public (AllowAny) ────────────────────────────────────────────────────────

class PublicClubListView(APIView):
    """Clubs (priority) plus individual — unclaimed — teams, in one payload so
    the site's Clubs page doesn't need two requests for what's always shown
    together."""
    permission_classes = [AllowAny]

    def get(self, request):
        search = request.query_params.get('search', '').strip()

        clubs_qs = Club.objects.filter(is_public=True).select_related('owner').prefetch_related('teams')
        if search:
            clubs_qs = clubs_qs.filter(name__icontains=search)

        clubs_data = PublicClubListSerializer(
            clubs_qs, many=True, context={'request': request}
        ).data
        # Verified clubs lead the grid, then by trophy count.
        clubs_data = sorted(
            clubs_data, key=lambda c: (not c['is_verified'], -c['trophies_count'], c['name'].lower())
        )

        teams_qs = Team.objects.filter(club__isnull=True, is_public=True)
        if search:
            teams_qs = teams_qs.filter(name__icontains=search)
        teams_data = TeamSerializer(
            teams_qs.order_by('name'), many=True, context={'request': request}
        ).data

        return Response({'clubs': clubs_data, 'individual_teams': teams_data})


class PublicClubDetailView(generics.RetrieveAPIView):
    serializer_class = PublicClubDetailSerializer
    permission_classes = [AllowAny]
    queryset = Club.objects.filter(is_public=True).select_related('owner').prefetch_related('teams')


# ── Manager (IsManagerPermission) ────────────────────────────────────────────

class ClubListCreateView(APIView):
    permission_classes = [IsManagerPermission]

    def get(self, request):
        search = request.query_params.get('search', '').strip()
        clubs = Club.objects.filter(created_by=request.user).select_related('owner')
        if search:
            clubs = clubs.filter(name__icontains=search)
        return Response(
            ClubSerializer(clubs.order_by('name'), many=True, context={'request': request}).data
        )

    def post(self, request):
        serializer = ClubCreateSerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

        data = serializer.validated_data
        owner = User.objects.create_user(
            username=data['username'], password=data['password'], role='club',
        )
        club = Club.objects.create(
            owner=owner,
            name=data['name'],
            logo=data.get('logo'),
            banner=data.get('banner'),
            captain_name=data.get('captain_name', ''),
            manager_name=data.get('manager_name', ''),
            bio=data.get('bio', ''),
            is_public=data.get('is_public', False),
            is_verified=data.get('is_verified', False),
            created_by=request.user,
        )
        return Response(
            {'id': club.id, 'name': club.name, 'username': owner.username},
            status=status.HTTP_201_CREATED,
        )


class ClubDetailView(APIView):
    permission_classes = [IsManagerPermission]

    def get(self, request, pk):
        try:
            club = Club.objects.filter(created_by=request.user).select_related('owner').prefetch_related('teams').get(pk=pk)
        except Club.DoesNotExist:
            return Response(status=status.HTTP_404_NOT_FOUND)
        return Response(ManagerClubDetailSerializer(club, context={'request': request}).data)

    def patch(self, request, pk):
        try:
            club = Club.objects.get(pk=pk, created_by=request.user)
        except Club.DoesNotExist:
            return Response(status=status.HTTP_404_NOT_FOUND)

        serializer = ClubSerializer(club, data=request.data, partial=True, context={'request': request})
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        try:
            club = Club.objects.get(pk=pk, created_by=request.user)
        except Club.DoesNotExist:
            return Response(status=status.HTTP_404_NOT_FOUND)

        club.owner.is_active = False
        club.owner.save(update_fields=['is_active'])
        club.soft_delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


class ClubSearchView(generics.ListAPIView):
    """Backs the manager-side ClubPicker (search-as-you-type when linking a
    Team to a Club from the fixture's Team Management tab)."""
    serializer_class = ClubSerializer
    permission_classes = [IsManagerPermission]

    def get_queryset(self):
        qs = Club.objects.filter(created_by=self.request.user).select_related('owner')
        search = self.request.query_params.get('search', '').strip()
        if search:
            qs = qs.filter(Q(name__icontains=search))
        return qs.order_by('name')[:20]


class TrophyListCreateView(APIView):
    """The manager's trophy "shelf" — reusable trophy designs awarded to
    tournament winners from the fixture Settings tab."""
    permission_classes = [IsManagerPermission]

    def get(self, request):
        search = request.query_params.get('search', '').strip()
        trophies = Trophy.objects.filter(created_by=request.user)
        if search:
            trophies = trophies.filter(title__icontains=search)
        return Response(
            TrophySerializer(trophies.order_by('-created_at'), many=True, context={'request': request}).data
        )

    def post(self, request):
        serializer = TrophySerializer(data=request.data)
        if not serializer.is_valid():
            return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)
        trophy = serializer.save(created_by=request.user)
        return Response(TrophySerializer(trophy, context={'request': request}).data, status=status.HTTP_201_CREATED)


class TrophyDetailView(APIView):
    permission_classes = [IsManagerPermission]

    def patch(self, request, pk):
        try:
            trophy = Trophy.objects.get(pk=pk, created_by=request.user)
        except Trophy.DoesNotExist:
            return Response(status=status.HTTP_404_NOT_FOUND)
        serializer = TrophySerializer(trophy, data=request.data, partial=True, context={'request': request})
        if serializer.is_valid():
            serializer.save()
            return Response(serializer.data)
        return Response(serializer.errors, status=status.HTTP_400_BAD_REQUEST)

    def delete(self, request, pk):
        try:
            trophy = Trophy.objects.get(pk=pk, created_by=request.user)
        except Trophy.DoesNotExist:
            return Response(status=status.HTTP_404_NOT_FOUND)
        # No soft-delete on Trophy (it's not shown anywhere on its own — only
        # through an award), but a trophy already awarded shouldn't vanish out
        # from under a completed competition, so block deletion while in use.
        # Checks every award relation a Trophy can be attached to — the 5
        # per-category FKs on FixtureCompetition plus individual PlayerBadge awards.
        in_use = (
            trophy.won_competitions.exists()
            or trophy.runner_up_competitions.exists()
            or trophy.most_goals_competitions.exists()
            or trophy.best_defence_competitions.exists()
            or trophy.best_player_competitions.exists()
            or trophy.player_badges.exists()
        )
        if in_use:
            return Response(
                {'error': 'This trophy has already been awarded and cannot be deleted.'},
                status=status.HTTP_400_BAD_REQUEST,
            )
        trophy.delete()
        return Response(status=status.HTTP_204_NO_CONTENT)


# ── Club self-service (IsClubPermission) ─────────────────────────────────────

class ClubProfileView(APIView):
    """The logged-in club's own profile — same shape as the manager detail view,
    including hidden trophies, so the portal can show what's toggled off."""
    permission_classes = [IsClubPermission]

    def get(self, request):
        try:
            club = Club.objects.select_related('owner').prefetch_related('teams').get(owner=request.user)
        except Club.DoesNotExist:
            return Response(status=status.HTTP_404_NOT_FOUND)
        return Response(ManagerClubDetailSerializer(club, context={'request': request}).data)


class ClubTrophyVisibilityView(APIView):
    """Lets a club toggle whether one of its awarded trophies (winner or
    runner-up) is shown on its public profile. The manager decides *what* was
    won; the club decides whether it's currently showcased."""
    permission_classes = [IsClubPermission]

    def patch(self, request, competition_id):
        placement = request.data.get('placement', 'winner')
        if placement not in ('winner', 'runner_up'):
            return Response({'error': 'placement must be "winner" or "runner_up".'}, status=status.HTTP_400_BAD_REQUEST)
        team_field = 'winner' if placement == 'winner' else 'runner_up'
        hidden_field = 'winner_trophy_hidden' if placement == 'winner' else 'runner_up_trophy_hidden'

        try:
            competition = FixtureCompetition.objects.select_related(f'{team_field}__club').get(
                pk=competition_id, **{f'{team_field}__club__owner': request.user},
            )
        except FixtureCompetition.DoesNotExist:
            return Response(status=status.HTTP_404_NOT_FOUND)

        trophy_hidden = request.data.get('trophy_hidden')
        if trophy_hidden is None:
            return Response({'error': 'trophy_hidden is required.'}, status=status.HTTP_400_BAD_REQUEST)

        setattr(competition, hidden_field, bool(trophy_hidden))
        competition.save(update_fields=[hidden_field])
        return Response({
            'competition_id': competition.id,
            'placement': placement,
            'trophy_hidden': getattr(competition, hidden_field),
        })
