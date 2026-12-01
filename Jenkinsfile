pipeline {
    agent { label 'python-linux' }

    options {
        skipDefaultCheckout()
        timeout(time: 90, unit: 'MINUTES')
        buildDiscarder(logRotator(numToKeepStr: '20'))
        disableConcurrentBuilds()
    }

    stages {
        stage('Checkout source') {
            steps {
                deleteDir()
                checkout scm
                sh '''
                    set -eu
                    mkdir -p artifacts
                    git rev-parse HEAD > artifacts/git-commit.txt
                    cat artifacts/git-commit.txt
                '''
            }
        }

        stage('Install dependencies') {
            steps {
                sh '''
                    set -eu
                    python3.12 -m venv .venv
                    .venv/bin/python -m pip install -r ci/jenkins-requirements.txt
                '''
            }
        }

        stage('Run pytest in parallel and export coverage') {
            steps {
                sh '''
                    set -eu
                    test_status=0
                    env -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY -u http_proxy -u https_proxy -u all_proxy \
                        -u NO_PROXY -u no_proxy -u SSL_CERT_FILE -u SSL_CERT_DIR \
                        .venv/bin/python -m pytest -n 2 --dist loadgroup -m 'not network' \
                        -p ci.pytest_worker_groups \
                        -p no:qtraceai_pytest_plugin --junitxml=artifacts/junit.xml \
                        tests || test_status=$?
                    case "$test_status" in
                        0|1)
                            # Read the combined coverage database once after the workers exit.
                            .venv/bin/python -m ci.export_qztrace_coverage
                            ;;
                    esac
                    exit "$test_status"
                '''
            }
        }
    }

    post {
        always {
            archiveArtifacts(
                artifacts: 'artifacts/**,qtraceai-reports/**,coverage-per-test/**',
                allowEmptyArchive: true
            )
            script {
                if (fileExists('artifacts/junit.xml')) {
                    junit 'artifacts/junit.xml'
                }
            }
        }
    }
}
