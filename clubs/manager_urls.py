from django.urls import path

from .views import (
    ClubDetailView,
    ClubListCreateView,
    ClubSearchView,
    TrophyDetailView,
    TrophyListCreateView,
)

urlpatterns = [
    path('clubs/', ClubListCreateView.as_view(), name='manager-club-list-create'),
    path('clubs/search/', ClubSearchView.as_view(), name='manager-club-search'),
    path('clubs/<int:pk>/', ClubDetailView.as_view(), name='manager-club-detail'),
    path('trophies/', TrophyListCreateView.as_view(), name='manager-trophy-list-create'),
    path('trophies/<int:pk>/', TrophyDetailView.as_view(), name='manager-trophy-detail'),
]
