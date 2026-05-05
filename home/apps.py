import os
import sys
from django.apps import AppConfig

_SKIP_SCHEDULER = {'migrate', 'makemigrations', 'shell', 'collectstatic',
                   'createsuperuser', 'check', 'test', 'dbshell'}


class HomeConfig(AppConfig):
    default_auto_field = 'django.db.models.BigAutoField'
    name = 'home'

    def ready(self):
        # Only start scheduler in runserver main process
        if set(sys.argv[1:2]) & _SKIP_SCHEDULER:
            return
        if os.environ.get('RUN_MAIN') == 'true' or not _is_reloader():
            self._start_live_engine()

    def _start_live_engine(self):
        try:
            from apscheduler.schedulers.background import BackgroundScheduler
            from apscheduler.triggers.interval import IntervalTrigger

            scheduler = BackgroundScheduler(timezone='Asia/Kolkata')

            from home.live_engine import tick
            scheduler.add_job(
                tick,
                trigger=IntervalTrigger(seconds=60),
                id='live_engine_tick',
                name='Live School Engine',
                replace_existing=True,
                max_instances=1,
                misfire_grace_time=30,
            )
            scheduler.start()
        except Exception as e:
            import logging
            logging.getLogger(__name__).warning(f'Live engine not started: {e}')


def _is_reloader():
    """True when running as the auto-reloader child process (Django devserver)."""
    return os.environ.get('RUN_MAIN') != 'true'
