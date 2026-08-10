"""
短剧演示样本入库服务。

职责: 将管线就绪的短剧数据落成 Screenplay / Series / Project /
ContentRewrite / Storyboard / CameraMovement，并同步阶段状态。
"""

from __future__ import annotations

import json
from dataclasses import dataclass

from django.contrib.auth import get_user_model
from django.db import transaction
from django.utils import timezone

from apps.content.models import CameraMovement, ContentRewrite, Storyboard
from apps.models.models import ModelProvider
from apps.projects.demo_content import unemployed_doctor as drama
from apps.projects.models import Project, ProjectModelConfig, ProjectStage, Series
from apps.projects.serializers import create_project_with_resources
from apps.projects.utils import parse_storyboard_json
from apps.prompts.models import PromptTemplateSet
from apps.scripts.models import Screenplay, ScreenplayEpisode

User = get_user_model()

COMPLETED_STAGES = ('rewrite', 'storyboard', 'camera_movement')


@dataclass
class SeedResult:
    user: object
    screenplay: Screenplay
    episode: ScreenplayEpisode
    series: Series
    project: Project
    storyboard_count: int
    created: bool


def get_or_create_seed_user(username: str = 'demo', password: str = 'demo123456'):
    user, created = User.objects.get_or_create(
        username=username,
        defaults={'email': f'{username}@example.com'},
    )
    if created:
        user.set_password(password)
        user.save(update_fields=['password'])
    return user, created


def _mark_stages_completed(project: Project, stage_types=COMPLETED_STAGES) -> None:
    now = timezone.now()
    ProjectStage.objects.filter(project=project, stage_type__in=stage_types).update(
        status='completed',
        completed_at=now,
        error_message='',
        output_data={'source': 'seed_unemployed_doctor_drama'},
    )


def _configure_project_ai_resources(project: Project) -> None:
    """绑定默认提示词集与 Mock 模型，便于继续跑文生图/图生视频。"""
    template_set = PromptTemplateSet.objects.filter(is_default=True, is_active=True).first()
    if template_set and project.prompt_template_set_id != template_set.id:
        project.prompt_template_set = template_set
        project.save(update_fields=['prompt_template_set', 'updated_at'])

    config, _ = ProjectModelConfig.objects.get_or_create(project=project)
    provider_map = {
        'rewrite_providers': ('llm', 'Mock LLM API'),
        'storyboard_providers': ('llm', 'Mock LLM API'),
        'camera_providers': ('llm', 'Mock LLM API'),
        'image_providers': ('text2image', 'Mock Text2Image API'),
        'video_providers': ('image2video', 'Mock Image2Video API'),
    }
    for field_name, (provider_type, provider_name) in provider_map.items():
        provider = ModelProvider.objects.filter(
            name=provider_name,
            provider_type=provider_type,
            is_active=True,
        ).first()
        if provider:
            getattr(config, field_name).set([provider])


def _upsert_storyboards(project: Project) -> int:
    payload = parse_storyboard_json(
        json.dumps(drama.build_storyboard_payload(), ensure_ascii=False)
    )
    count = 0
    for scene in payload['scenes']:
        storyboard, _ = Storyboard.objects.update_or_create(
            project=project,
            sequence_number=scene['scene_number'],
            defaults={
                'scene_description': scene.get('shot_type', ''),
                'narration_text': scene.get('narration', ''),
                'image_prompt': scene.get('visual_prompt', ''),
                'duration_seconds': float(scene.get('duration', 3.0)),
                'generation_metadata': {
                    'shot_type': scene.get('shot_type', ''),
                    'raw_scene_data': scene,
                    'source': 'seed_unemployed_doctor_drama',
                },
            },
        )
        camera = drama.CAMERA_MOVEMENTS.get(scene['scene_number'], {})
        CameraMovement.objects.update_or_create(
            storyboard=storyboard,
            defaults={
                'movement_type': camera.get('movement_type', ''),
                'movement_params': {'description': camera.get('description', '')},
                'generation_metadata': {'source': 'seed_unemployed_doctor_drama'},
            },
        )
        count += 1
    return count


@transaction.atomic
def seed_unemployed_doctor_drama(
    username: str = 'demo',
    password: str = 'demo123456',
    reset: bool = False,
) -> SeedResult:
    """
    创建或更新失业医生短剧演示项目。

    Args:
        username: 归属用户名，不存在则创建
        password: 新用户密码
        reset: 若已存在同名项目，是否清空分镜后重建内容
    """
    user, _ = get_or_create_seed_user(username=username, password=password)

    screenplay, _ = Screenplay.objects.get_or_create(
        user=user,
        title=drama.SCREENPLAY_TITLE,
        defaults={
            'description': drama.SCREENPLAY_DESCRIPTION,
            'status': 'in_progress',
        },
    )
    if screenplay.description != drama.SCREENPLAY_DESCRIPTION:
        screenplay.description = drama.SCREENPLAY_DESCRIPTION
        screenplay.status = 'in_progress'
        screenplay.save(update_fields=['description', 'status', 'updated_at'])

    episode, _ = ScreenplayEpisode.objects.update_or_create(
        screenplay=screenplay,
        episode_number=drama.EPISODE_NUMBER,
        defaults={
            'episode_title': drama.EPISODE_TITLE,
            'content': drama.ORIGINAL_TOPIC,
            'sort_order': drama.EPISODE_NUMBER,
        },
    )

    series, _ = Series.objects.get_or_create(
        user=user,
        name=drama.SERIES_NAME,
        defaults={'description': drama.SERIES_DESCRIPTION},
    )

    project = (
        Project.objects.filter(
            user=user,
            series=series,
            episode_number=drama.EPISODE_NUMBER,
        )
        .select_related('content_rewrite')
        .first()
    )

    created = False
    if project is None:
        project = create_project_with_resources(
            {
                'name': drama.PROJECT_NAME,
                'description': drama.PROJECT_DESCRIPTION,
                'original_topic': drama.ORIGINAL_TOPIC,
                'series': series,
                'screenplay': screenplay,
                'episode_number': drama.EPISODE_NUMBER,
                'episode_title': drama.EPISODE_TITLE,
                'sort_order': drama.EPISODE_NUMBER,
                'status': 'draft',
            },
            user,
        )
        created = True
    else:
        project.name = drama.PROJECT_NAME
        project.description = drama.PROJECT_DESCRIPTION
        project.original_topic = drama.ORIGINAL_TOPIC
        project.screenplay = screenplay
        project.episode_title = drama.EPISODE_TITLE
        project.sort_order = drama.EPISODE_NUMBER
        project.save(
            update_fields=[
                'name',
                'description',
                'original_topic',
                'screenplay',
                'episode_title',
                'sort_order',
                'updated_at',
            ]
        )
        if reset:
            Storyboard.objects.filter(project=project).delete()

    ContentRewrite.objects.update_or_create(
        project=project,
        defaults={
            'original_text': drama.ORIGINAL_TOPIC,
            'rewritten_text': drama.REWRITTEN_TEXT,
            'prompt_used': 'seed:unemployed_doctor_drama',
            'generation_metadata': {
                'source': 'seed_unemployed_doctor_drama',
                'pipeline_stages_seeded': list(COMPLETED_STAGES),
            },
        },
    )

    storyboard_count = _upsert_storyboards(project)
    _configure_project_ai_resources(project)
    _mark_stages_completed(project)

    return SeedResult(
        user=user,
        screenplay=screenplay,
        episode=episode,
        series=series,
        project=project,
        storyboard_count=storyboard_count,
        created=created,
    )
