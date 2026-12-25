FROM python:3.12-alpine
WORKDIR /app
COPY app.py comfy_workflow.py comfy_client.py puppet_export.py ./
COPY templates/ templates/
EXPOSE 8080
CMD ["python", "-B", "app.py"]
