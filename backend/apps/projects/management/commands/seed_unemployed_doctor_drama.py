"""
将《诊所倒闭了，但我开了个“人间急救”》写入 ai_story 领域模型。

用法:
  python manage.py seed_unemployed_doctor_drama
  python manage.py seed_unemployed_doctor_drama --username demo --reset
  python manage.py seed_unemployed_doctor_drama --run-media
"""

from django.core.management.base import BaseCommand

from apps.projects.services_seed_drama import seed_unemployed_doctor_drama


class Command(BaseCommand):
    help = 'Seed unemployed-doctor comedy short drama into Project pipeline models'

    def add_arguments(self, parser):
        parser.add_argument(
            '--username',
            default='demo',
            help='Project owner username (created if missing)',
        )
        parser.add_argument(
            '--password',
            default='demo123456',
            help='Password used when creating a new user',
        )
        parser.add_argument(
            '--reset',
            action='store_true',
            help='Delete existing storyboards before re-seeding scene data',
        )
        parser.add_argument(
            '--run-media',
            action='store_true',
            help='Enqueue mock text2image then image2video Celery tasks after seeding',
        )

    def handle(self, *args, **options):
        result = seed_unemployed_doctor_drama(
            username=options['username'],
            password=options['password'],
            reset=options['reset'],
        )

        action = 'Created' if result.created else 'Updated'
        self.stdout.write(self.style.SUCCESS(
            f'{action} project {result.project.id} '
            f'({result.project.name}) with {result.storyboard_count} storyboards'
        ))
        self.stdout.write(f'Series: {result.series.name} ({result.series.id})')
        self.stdout.write(f'Screenplay: {result.screenplay.title} ({result.screenplay.id})')
        self.stdout.write(
            f'Episode: #{result.episode.episode_number} {result.episode.episode_title}'
        )
        self.stdout.write(f'Owner: {result.user.username}')
        self.stdout.write(
            'Stages marked completed: rewrite, storyboard, camera_movement'
        )

        if options['run_media']:
            from apps.projects.tasks import (
                execute_image2video_stage,
                execute_text2image_stage,
            )

            project_id = str(result.project.id)
            user_id = result.user.id
            image_task = execute_text2image_stage.delay(
                project_id=project_id,
                force_regenerate=True,
                user_id=user_id,
            )
            self.stdout.write(f'Queued image_generation task: {image_task.id}')
            # Chain-like wait is left to Celery worker; enqueue video after image
            # by calling eagerly only when result is ready would block too long.
            # Instead enqueue video immediately; processor skips until images exist
            # unless force_regenerate. So wait for image task briefly via get().
            image_task.get(timeout=600)
            video_task = execute_image2video_stage.delay(
                project_id=project_id,
                force_regenerate=True,
                user_id=user_id,
            )
            self.stdout.write(f'Queued video_generation task: {video_task.id}')
            video_task.get(timeout=600)
            self.stdout.write(self.style.SUCCESS(
                'Media stages finished: image_generation + video_generation'
            ))
