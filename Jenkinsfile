// Prerequis : Jenkins tourne directement sur ce PC Windows (pas dans Docker),
// et un credential "Secret text" nomme copilot-github-token existe.
pipeline {
    agent any
    options { disableConcurrentBuilds() }
    environment {
        AGENT_DIR = 'C:\\istqb\\GENAI\\student-qa-agent'
        PY = 'C:\\Python314\\python.exe'
    }
    stages {
        stage('Analyse de la spec') {
            steps {
                withCredentials([string(credentialsId: 'copilot-github-token',
                                        variable: 'COPILOT_GITHUB_TOKEN')]) {
                    dir(env.AGENT_DIR) {
                        bat '"%PY%" workflow\\run_agent.py analyser'
                    }
                }
            }
        }
        stage('Controle Jira') {
            steps {
                dir(env.AGENT_DIR) {
                    bat '"%PY%" workflow\\run_agent.py verifier'
                    archiveArtifacts artifacts: 'output/stories/backlog.*'
                }
            }
        }
        stage('Validation humaine') {
            steps {
                script {
                    env.CLE_CONFIRMEE = input(
                        message: 'backlog.md relu : creer les Stories dans Jira ?',
                        ok: 'Creer',
                        parameters: [string(name: 'CLE',
                            description: 'Tapez la cle du projet Jira (project.key)')]
                    ).trim()
                    if (!(env.CLE_CONFIRMEE ==~ /[A-Z][A-Z0-9_]+/)) {
                        error 'Cle de projet invalide'
                    }
                }
            }
        }
        stage('Creation Jira') {
            steps {
                dir(env.AGENT_DIR) {
                    // Le script refuse si la cle differe de config/project.yaml
                    bat '"%PY%" workflow\\run_agent.py creer --confirme %CLE_CONFIRMEE%'
                }
            }
        }
    }
}
