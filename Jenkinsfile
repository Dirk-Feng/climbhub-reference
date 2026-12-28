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
      steps {
        sh 'mkdir -p .run/jenkins11/acceptance && : > .run/jenkins11/acceptance/latest'
        sh 'CAPTURE=1 ./demo test --yes'
      }
      post {
        always {
          junit allowEmptyResults: true, testResults: '.run/jenkins11/target/*-reports/TEST-*.xml'
          script {
            def base = '.run/jenkins11/acceptance'
            if (fileExists("${base}/latest")) {
              def current = readFile("${base}/latest").trim()
              if (current && !(current ==~ /[0-9]{8}T[0-9]{6}Z-[a-f0-9]{12}/)) { error('验收编号格式错误') }
              def folder = "${base}/${current}"
              if (current) archiveArtifacts allowEmptyArchive: true, artifacts: "${folder}/*.json,${folder}/evidence/verification/*.json,${folder}/evidence/screens/browser.json"
            }
          }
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
