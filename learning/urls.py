from django.contrib.auth import views as auth_views
from django.urls import path, reverse_lazy
from django.views.generic import RedirectView

from apps.accounts.ratelimit import limit as ratelimit, post_field
from . import views


_login_view = ratelimit(
    rules=[
        {'key': 'ip', 'rate': '5/m'},
        {'key': post_field('username'), 'rate': '20/h'},
    ],
    redirect_to='login',
)(auth_views.LoginView.as_view(template_name='registration/login.html'))


urlpatterns = [
    path('', views.home, name='home'),
    path('register/', views.register, name='register'),
    path('login/', _login_view, name='login'),
    path('logout/', auth_views.LogoutView.as_view(next_page=reverse_lazy('home')), name='logout'),
    path('accounts/login/', RedirectView.as_view(pattern_name='login'), name='accounts_login'),
    path('accounts/logout/', RedirectView.as_view(pattern_name='logout'), name='accounts_logout'),
    path('dashboard/', views.dashboard, name='dashboard'),
    path('paths/', views.path_list, name='path_list'),
    path('paths/<int:path_id>/', views.path_detail, name='path_detail'),
    path('lessons/<int:lesson_id>/', views.lesson_detail, name='lesson_detail'),
    path('lessons/<int:lesson_id>/complete/', views.complete_lesson, name='complete_lesson'),
    path('dungeons/', views.dungeon_list, name='dungeon_list'),
    path('dungeons/<int:dungeon_id>/', views.dungeon_detail, name='dungeon_detail'),
    path('dungeons/<int:dungeon_id>/enter/', views.enter_dungeon, name='enter_dungeon'),
    path('dungeons/<int:dungeon_id>/stage/<int:stage_id>/complete/', views.complete_dungeon_stage, name='complete_dungeon_stage'),
    path('dungeons/<int:dungeon_id>/stage/<int:stage_id>/submit/', views.submit_game_result_view, name='submit_game_result'),
    path('dungeons/<int:dungeon_id>/state/', views.dungeon_state_view, name='dungeon_state'),
    path('dungeons/<int:dungeon_id>/item/use/', views.use_item, name='use_item'),
    path('dungeons/<int:dungeon_id>/chest/<int:chest_id>/open/', views.open_chest, name='open_chest'),
    path('leaderboard/', views.leaderboard, name='leaderboard'),
    path('profile/', views.profile, name='profile'),
]
