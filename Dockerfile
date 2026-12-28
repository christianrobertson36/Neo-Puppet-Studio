FROM python:3.12-alpine
WORKDIR /app
RUN pip install --no-cache-dir Pillow==11.3.0
COPY app.py rig_validation.py director_puppets.py director_bundle.py face_slots.py native_walk.py walk_upgrade.py jet_rig.py character_views.py comfy_workflow.py comfy_client.py puppet_export.py fit_layers.py rig_geometry.py ./
COPY templates/ templates/
EXPOSE 8080
CMD ["python", "-B", "app.py"]
