# SPDX-License-Identifier: MIT
"""Publish a new immutable version of the repository's translation agent."""

from azure.ai.projects import AIProjectClient

from agents.translation import definition
from services.config import credential, required


def main():
    with AIProjectClient(
        endpoint=required("FOUNDRY_PROJECT_ENDPOINT"),
        credential=credential(),
        retry_total=0,
    ) as project:
        agent = project.agents.create_version(
            agent_name=required("TRANSLATION_AGENT_NAME"),
            definition=definition(),
        )
    print(f"Published translation agent version {agent.version}.")
    print(f"Set TRANSLATION_AGENT_VERSION={agent.version} to select it; configuration was not changed.")


if __name__ == "__main__":
    main()
