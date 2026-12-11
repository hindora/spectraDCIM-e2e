// CI pipeline for the spectraDCIM alarm end-to-end suite (Windows agent).
// Setup and usage: docs/ci.md
//
// Automatic builds (new commit, weekday schedule) run only the unit and the
// read-only smoke tests. Faults are injected only in a build started by hand
// with ALLOW_INJECT ticked, and only against Faber.

pipeline {
    agent any

    options {
        disableConcurrentBuilds()   // one fault at a time on a shared estate
        timestamps()
        timeout(time: 6, unit: 'HOURS')
        buildDiscarder(logRotator(numToKeepStr: '30', artifactNumToKeepStr: '10'))
    }

    triggers {
        pollSCM('H/5 * * * *')
        cron('H 10 * * 1-5')
    }

    parameters {
        choice(name: 'TARGET', choices: ['faber', 'demo'],
               description: 'Environment under test. Needs the credential dcim-e2e-env-<target>.')
        booleanParam(name: 'ALLOW_INJECT', defaultValue: false,
               description: 'Inject LIVE faults into the simulator (Faber only).')
        choice(name: 'SUITE', choices: ['server', 'network', 'all'],
               description: 'Fault tests to run. Used only with ALLOW_INJECT.')
        booleanParam(name: 'INCLUDE_SLOW', defaultValue: false,
               description: 'Also run the 5-30 minute fault cases.')
        string(name: 'KEYWORD', defaultValue: '',
               description: 'Optional pytest -k filter for fault tests, e.g. SRV-TMP-01')
        booleanParam(name: 'API_ONLY', defaultValue: false,
               description: 'Skip the browser checks.')
    }

    environment {
        E2E_TARGET = "${params.TARGET ?: 'faber'}"
        // Outside the workspace, so an undo record survives a wiped or aborted build.
        E2E_LEDGER = "${env.JENKINS_HOME}\\e2e-state\\ledger.${params.TARGET ?: 'faber'}.json"
        PYTHONUTF8 = '1'
        PYTHONUNBUFFERED = '1'
        PY = '.venv\\Scripts\\python.exe'
    }

    stages {
        stage('Check request') {
            steps {
                script {
                    if (!(params.KEYWORD ?: '').matches('[A-Za-z0-9_ -]*')) {
                        error 'KEYWORD may hold only letters, digits, spaces, "_" and "-".'
                    }
                    if (params.ALLOW_INJECT) {
                        if (!currentBuild.getBuildCauses('hudson.model.Cause$UserIdCause')) {
                            error 'Fault injection is allowed only in a build started by hand.'
                        }
                        if (env.E2E_TARGET != 'faber') {
                            error 'Fault injection from Jenkins is allowed against faber only.'
                        }
                    }
                }
            }
        }

        stage('Setup') {
            steps {
                bat '''
                    @echo off
                    if exist reports rmdir /s /q reports
                    mkdir reports\\junit
                    if not exist "%JENKINS_HOME%\\e2e-state" mkdir "%JENKINS_HOME%\\e2e-state"
                    if not exist %PY% py -3 -m venv .venv || exit /b 1
                    %PY% -m pip install --disable-pip-version-check -q -e . allure-pytest || exit /b 1
                    %PY% -m playwright install chromium || exit /b 1
                '''
            }
        }

        stage('Unit tests') {
            steps {
                bat '%PY% -m pytest -m unit --alluredir=reports/allure-results --junitxml=reports/junit/unit.xml --output=reports/artifacts/unit'
            }
        }

        stage('Smoke tests (read-only)') {
            steps {
                withCredentials([file(credentialsId: "dcim-e2e-env-${env.E2E_TARGET}", variable: 'ENV_FILE')]) {
                    bat '@copy /y "%ENV_FILE%" ".env.%E2E_TARGET%" >nul'
                }
                script {
                    def apiOnly = params.API_ONLY ? '--api-only' : ''
                    runPytest("-m smoke ${apiOnly} --junitxml=reports/junit/smoke.xml --output=reports/artifacts/smoke")
                }
            }
        }

        stage('Fault tests (live injection)') {
            when {
                expression { params.ALLOW_INJECT && currentBuild.currentResult == 'SUCCESS' }
            }
            steps {
                script {
                    def marks = params.SUITE == 'all' ? 'inject' : "inject and ${params.SUITE}"
                    if (!params.INCLUDE_SLOW) {
                        marks += ' and not slow'
                    }
                    def args = "--allow-inject -m \"${marks}\""
                    if (params.KEYWORD?.trim()) {
                        args += " -k \"${params.KEYWORD.trim()}\""
                    }
                    if (params.API_ONLY) {
                        args += ' --api-only'
                    }
                    env.INJECTED = 'true'
                    runPytest("${args} --junitxml=reports/junit/faults.xml --output=reports/artifacts/faults")
                }
            }
        }
    }

    post {
        always {
            script {
                // Also runs after a failed or aborted build: nothing may stay faulted.
                if (env.INJECTED == 'true') {
                    if (bat(returnStatus: true, script: '%PY% tools\\cleanup.py --target %E2E_TARGET%') != 0) {
                        currentBuild.result = 'FAILURE'
                        echo 'CLEANUP FAILED: faults may still be active. Run tools/cleanup.py by hand (docs/ci.md).'
                    }
                }
            }
            junit testResults: 'reports/junit/*.xml', allowEmptyResults: true
            script {
                // Needs the Allure Jenkins plugin and a tool named "allure" (docs/ci.md).
                if (fileExists('reports/allure-results')) {
                    try {
                        allure includeProperties: false, commandline: 'allure',
                               results: [[path: 'reports/allure-results']]
                    } catch (Exception e) {
                        echo "Allure report failed: ${e.message}"
                    }
                }
            }
            archiveArtifacts artifacts: 'reports/**', allowEmptyArchive: true
        }
        cleanup {
            bat '@if exist ".env.%E2E_TARGET%" del /q ".env.%E2E_TARGET%"'
        }
    }
}

// pytest exit 1 = tests failed (UNSTABLE); anything else = the run itself broke.
def runPytest(String args) {
    def rc = bat(returnStatus: true, script: "%PY% -m pytest --alluredir=reports/allure-results ${args}")
    if (rc == 1) {
        unstable('Some tests failed.')
    } else if (rc != 0) {
        error "pytest exited with code ${rc}"
    }
}
