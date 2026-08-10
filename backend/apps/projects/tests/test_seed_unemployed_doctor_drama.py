import json

from django.contrib.auth import get_user_model
from django.test import TestCase

from apps.content.models import CameraMovement, ContentRewrite, Storyboard
from apps.projects.demo_content.unemployed_doctor import STORYBOARD_SCENES
from apps.projects.models import ProjectStage
from apps.projects.services_seed_drama import seed_unemployed_doctor_drama
from apps.projects.utils import parse_storyboard_json


User = get_user_model()


class SeedUnemployedDoctorDramaTests(TestCase):
    def test_storyboard_payload_matches_parser_contract(self):
        from apps.projects.demo_content.unemployed_doctor import build_storyboard_payload

        payload = parse_storyboard_json(
            json.dumps(build_storyboard_payload(), ensure_ascii=False)
        )
        self.assertEqual(len(payload['scenes']), 10)
        self.assertEqual(payload['scenes'][0]['shot_type'], '全景')

    def test_seed_creates_pipeline_domain_models(self):
        result = seed_unemployed_doctor_drama(username='drama-user')

        self.assertTrue(result.created)
        self.assertEqual(result.storyboard_count, len(STORYBOARD_SCENES))
        self.assertEqual(result.project.episode_title, '开业第一天')
        self.assertEqual(result.project.screenplay_id, result.screenplay.id)
        self.assertIsNotNone(result.project.prompt_template_set_id)

        rewrite = ContentRewrite.objects.get(project=result.project)
        self.assertTrue(rewrite.rewritten_text)
        self.assertIn('人间急救', rewrite.original_text)

        storyboards = list(
            Storyboard.objects.filter(project=result.project).order_by('sequence_number')
        )
        self.assertEqual(len(storyboards), 10)
        self.assertEqual(storyboards[0].scene_description, '全景')
        self.assertTrue(storyboards[0].image_prompt)

        cameras = CameraMovement.objects.filter(storyboard__project=result.project)
        self.assertEqual(cameras.count(), 10)
        self.assertTrue(cameras.first().movement_params.get('description'))

        completed = ProjectStage.objects.filter(
            project=result.project,
            stage_type__in=['rewrite', 'storyboard', 'camera_movement'],
            status='completed',
        ).count()
        self.assertEqual(completed, 3)

        config = result.project.model_config
        self.assertTrue(config.image_providers.filter(provider_type='text2image').exists())
        self.assertTrue(config.video_providers.filter(provider_type='image2video').exists())

    def test_seed_is_idempotent(self):
        first = seed_unemployed_doctor_drama(username='drama-user')
        second = seed_unemployed_doctor_drama(username='drama-user', reset=True)

        self.assertFalse(second.created)
        self.assertEqual(first.project.id, second.project.id)
        self.assertEqual(
            Storyboard.objects.filter(project=second.project).count(),
            len(STORYBOARD_SCENES),
        )
        self.assertEqual(User.objects.filter(username='drama-user').count(), 1)
