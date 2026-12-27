// Dedicated, local Docker worker. Full pressure and multi-process failures are opt-in.
pipeline {
  agent { label 'climbhub-reference' }
  options { disableConcurrentBuilds(); timeout(time: 75, unit: 'MINUTES') }
  parameters { booleanParam(name: 'FAULTS', defaultValue: false, description: '执行隔离中间件故障实验') }
  environment {
    CLIMB_INSTANCE = 'jenkins11'
    CLIMB_PORT_BASE = '22740'
    CLIMBHUB_MODEL_MODE = 'offline'
  }
  stages {
    stage('Toolchain + static checks') {
      steps {
        sh './demo doctor'
        sh 'python3 -m compileall -q demo infra experiments tests assistant'
        sh 'git diff --check'
      }
    }
    stage('Build, unit tests, MySQL integration, browser and races') {
      steps { sh 'CAPTURE=1 ./demo test --yes' }
      post {
        always {
          junit allowEmptyResults: true, testResults: '.run/jenkins11/target/*-reports/TEST-*.xml'
          archiveArtifacts allowEmptyArchive: true, artifacts: '.run/jenkins11/.run/*.json,.run/jenkins11/evidence/verification/*.json,.run/jenkins11/evidence/screens/browser.json'
        }
      }
    }
    stage('Fault recovery') {
      when { expression { params.FAULTS } }
      steps { sh './demo faults --yes' }
    }
  }
  post {
    always {
      sh './demo down'
      archiveArtifacts allowEmptyArchive: true, artifacts: '.run/jenkins11/evidence/performance/*.json'
    }
  }
}
