// Disposable, single-tenant, self-hosted agent. No cloud runners or remote model keys required.
pipeline {
  agent { label 'climbhub-reference' }
  options { disableConcurrentBuilds(); timeout(time: 45, unit: 'MINUTES') }
  environment { CLIMBHUB_MODEL_MODE = 'offline' }
  stages {
    stage('Toolchain') { steps { sh './demo doctor' } }
    stage('Java + Testcontainers + Agent + browser + races') {
      steps { sh 'CAPTURE=1 ./demo test --yes' }
    }
    stage('Redis and Kafka recovery') { steps { sh './demo faults --yes' } }
  }
  post {
    always {
      sh './demo down'
      junit allowEmptyResults: true, testResults: 'target/surefire-reports/*.xml'
      archiveArtifacts allowEmptyArchive: true, artifacts: 'evidence/**/*.json,evidence/screens/*.png'
    }
  }
}
