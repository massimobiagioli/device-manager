// CI/CD on the MagicBox Jenkins. The job is created by `make deploy` from the
// MagicBox apps registry; its name is the app name (stack, container, URL path).
// Every branch: lint + unit tests. Branch main only: build the image on
// MagicBox, push it to the MagicBox registry, deploy the Portainer stack
// (which pulls it from the registry), check the new container is healthy.
pipeline {
  agent { label 'docker' }

  options {
    timestamps()
    disableConcurrentBuilds()
    buildDiscarder(logRotator(numToKeepStr: '20'))
  }

  stages {
    stage('Prepare') {
      steps {
        script {
          // Multibranch: JOB_NAME is "<app>/<branch>".
          env.APP = env.JOB_NAME.split('/')[0]
          env.TAG = sh(script: 'git rev-parse --short=12 HEAD', returnStdout: true).trim()
          // MagicBox Docker registry (ADR-0020); the host engine trusts its CA.
          env.REGISTRY = 'magicbox.local:5000'
          env.IMAGE = "${env.REGISTRY}/${env.APP}:${env.TAG}"
          env.CI_IMAGE = "magicbox/${env.APP}-ci:${env.TAG}"
        }
        // The agent drives the MagicBox Docker engine: workspace bind mounts would
        // point at host paths, so lint and tests run in an image built from the repo.
        sh 'docker build --target ci -t "$CI_IMAGE" .'
      }
    }

    stage('Lint') {
      steps {
        sh 'docker run --rm "$CI_IMAGE" sh -c "ruff check . && ruff format --check ."'
      }
    }

    stage('Test') {
      steps {
        sh 'docker run --rm "$CI_IMAGE" pytest -q'
      }
    }

    stage('Build') {
      when { branch 'main' }
      steps {
        sh 'docker build -t "$IMAGE" .'
      }
    }

    stage('Push') {
      when { branch 'main' }
      steps {
        withCredentials([usernamePassword(credentialsId: 'registry',
                                          usernameVariable: 'REGISTRY_USER',
                                          passwordVariable: 'REGISTRY_PASSWORD')]) {
          // Throwaway client config: the login does not outlive this step.
          sh '''
            DOCKER_CONFIG=$(mktemp -d); export DOCKER_CONFIG
            trap 'rm -rf "$DOCKER_CONFIG"' EXIT
            printf '%s' "$REGISTRY_PASSWORD" | docker login --username "$REGISTRY_USER" --password-stdin "$REGISTRY"
            docker push "$IMAGE"
          '''
        }
      }
    }

    stage('Deploy') {
      when { branch 'main' }
      steps {
        withCredentials([string(credentialsId: 'portainer-api-token', variable: 'PORTAINER_TOKEN')]) {
          // Host network + loopback: ufw admits Portainer (9443) only from the LAN.
          // The host port comes from the apps registry written by `make deploy`.
          sh '''
            docker run --rm --network host --add-host magicbox.local:127.0.0.1 \
              -v /opt/magicbox/portainer/certs/ca.crt:/run/magicbox-ca.crt:ro \
              -v /opt/magicbox/apps:/run/magicbox-apps:ro \
              -e PORTAINER_TOKEN -e APP_NAME="$APP" -e IMAGE_TAG="$TAG" \
              "$CI_IMAGE" python deploy/portainer_deploy.py
          '''
        }
      }
    }

    stage('Verify') {
      when { branch 'main' }
      steps {
        sh '''
          services="$APP-ingest-gateway $APP-celery-worker $APP-celery-beat"
          for i in $(seq 1 36); do
            image=$(docker inspect -f '{{.Config.Image}}' "$APP" 2>/dev/null || true)
            health=$(docker inspect -f '{{.State.Health.Status}}' "$APP" 2>/dev/null || true)
            waiting=""
            for name in $services; do
              status=$(docker inspect -f '{{.State.Status}}' "$name" 2>/dev/null || true)
              service_health=$(docker inspect -f '{{.State.Health.Status}}' "$name" 2>/dev/null || true)
              if [ "$status" != running ] || [ "$service_health" != healthy ]; then
                waiting="$waiting $name($status/$service_health)"
              fi
            done
            if [ "$image" = "$IMAGE" ] && [ "$health" = healthy ] && [ -z "$waiting" ]; then
              env_dump=$(docker inspect -f '{{range .Config.Env}}{{println .}}{{end}}' "$APP" 2>/dev/null || true)
              missing=""
              for required in DATABASE_URL QUEUE_USERNAME QUEUE_PASSWORD MQTT_USERNAME MQTT_PASSWORD DEEPSEEK_API_KEY; do
                value=$(printf '%s\n' "$env_dump" | sed -n "s/^${required}=//p" | head -n 1)
                if [ -z "$value" ]; then
                  missing="$missing $required"
                fi
              done
              playbook_backend=$(printf '%s\n' "$env_dump" | sed -n 's/^PLAYBOOK_STORAGE_BACKEND=//p' | head -n 1)
              if [ "$playbook_backend" = "s3" ]; then
                for required in PLAYBOOK_S3_ACCESS_KEY PLAYBOOK_S3_SECRET_KEY; do
                  value=$(printf '%s\n' "$env_dump" | sed -n "s/^${required}=//p" | head -n 1)
                  if [ -z "$value" ]; then
                    missing="$missing $required"
                  fi
                done
              fi
              if [ -n "$missing" ]; then
                echo "Missing/empty runtime env on $APP:$missing"
                echo "Set them in the Portainer stack environment and map them in deploy/stack.yml."
                exit 1
              fi
              echo "$APP and Celery services are running $IMAGE: https://magicbox.local/$APP"
              exit 0
            fi
            sleep 5
          done
          echo "$APP did not become ready with $IMAGE (image: $image, health: $health, waiting:$waiting)"
          for name in "$APP" $services; do
            echo "--- logs $name"
            docker logs --tail 60 "$name" || true
          done
          exit 1
        '''
      }
    }
  }

  post {
    always {
      sh 'docker rmi "$CI_IMAGE" || true'
    }
    success {
      script {
        if (env.BRANCH_NAME == 'main') {
          // Keep only the deployed image locally; every tag stays in the registry.
          // magicbox/$APP: local-only images of template versions before the registry.
          sh '''
            docker images "$REGISTRY/$APP" --format '{{.Tag}}' | grep -vx "$TAG" \
              | xargs -r -I{} docker rmi "$REGISTRY/$APP:{}" || true
            docker images "magicbox/$APP" --format '{{.Repository}}:{{.Tag}}' \
              | xargs -r docker rmi || true
          '''
        }
      }
    }
  }
}
