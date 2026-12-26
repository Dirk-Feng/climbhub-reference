// Disposable, single-tenant, self-hosted agent. No cloud runners or remote model keys required.
pipeline {
  agent { label 'climbhub-reference' }
  options { disableConcurrentBuilds(); timeout(time: 45, unit: 'MINUTES') }
  environment { CLIMBHUB_MODEL_MODE = 'offline' }
  stages {
    stage('Toolchain') { steps { sh './demo doctor' } }
    stage('Java + Testcontainers + Agent + browser + races') {
      steps { sh 'CAPTURE=1 ./demo test --yes' }
      post {
        always {
          // The next stage runs mvn clean. Publish the actual IT reports first.
          junit allowEmptyResults: true, testResults: 'target/surefire-reports/*.xml'
          archiveArtifacts allowEmptyArchive: true, artifacts: '.run/round3.json,.run/original.json,.run/consent.json,.run/context.json,.run/persistence.json,evidence/**/*.png,evidence/screens/browser.json'
        }
      }
    }
    stage('Redis and Kafka recovery') { steps { sh './demo faults --yes' } }
  }
  post {
    always {
      sh './demo down'
      archiveArtifacts allowEmptyArchive: true, artifacts: 'evidence/performance/coherence.json,evidence/performance/faults.json'
    }
  }
}
