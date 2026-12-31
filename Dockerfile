FROM python:3.12-alpine
WORKDIR /app
RUN apk add --no-cache ffmpeg font-dejavu && pip install --no-cache-dir Pillow==11.3.0 numpy==2.2.6
COPY app.py standard_rig.py script_editor.py voice_system.py integrations.py series_manager.py server_render.py scene_animation.py mouth_rig.py universal_import.py universal_triggers.py universal_combined.py rig_validation.py director_puppets.py director_bundle.py face_slots.py native_walk.py walk_upgrade.py jet_rig.py character_views.py character_delete.py comfy_workflow.py comfy_client.py puppet_export.py puppet_identity.py fit_layers.py rig_geometry.py psd_photoshop.py ./
COPY templates/ templates/
COPY docs/ docs/
EXPOSE 8080
CMD ["python", "-B", "app.py"]
