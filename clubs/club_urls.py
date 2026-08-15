from django.urls import path

from .views import ClubProfileView, ClubTrophyVisibilityView

urlpatterns = [
    path('profile/', ClubProfileView.as_view(), name='club-profile'),
    path('trophies/<int:competition_id>/', ClubTrophyVisibilityView.as_view(), name='club-trophy-visibility'),
]
