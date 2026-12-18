"""GraphQL queries (read-only)."""

from __future__ import annotations

import json

AUTHOR = "author { __typename login }"

ACCOUNT_QUERY = (
    """
query Account(
  $cursor: String
  $search: String!
  $withSearch: Boolean!
  $withStarred: Boolean!
  $withDiscussions: Boolean!
) {
  viewer {
    login
    databaseId
    url
    followers { totalCount }
    following { totalCount }
    repositories(
      first: 50
      after: $cursor
      ownerAffiliations: OWNER
      orderBy: { field: PUSHED_AT, direction: DESC }
    ) {
      totalCount
      pageInfo { hasNextPage endCursor }
      nodes {
        databaseId
        nameWithOwner
        url
        isPrivate
        isArchived
        isFork
        pushedAt
        hasDiscussionsEnabled
        defaultBranchRef { name }
        stargazerCount
        forkCount
        watchers(first: 100) { totalCount nodes { login } }
        issues(states: OPEN) { totalCount }
        pullRequests(states: OPEN) { totalCount }
        stargazers(last: 20) { edges { starredAt node { __typename login } } }
        forks(first: 20, orderBy: { field: CREATED_AT, direction: DESC }) {
          nodes { nameWithOwner url createdAt owner { login } }
        }
        discussions(first: 10, orderBy: { field: UPDATED_AT, direction: DESC })
          @include(if: $withDiscussions) {
          totalCount
          nodes {
            number
            title
            url
            createdAt
            AUTHOR
            isAnswered
            answer { url AUTHOR }
            comments(last: 1) { totalCount nodes { url createdAt AUTHOR } }
          }
        }
      }
    }
    starredRepositories(
      first: 100
      orderBy: { field: STARRED_AT, direction: DESC }
    ) @include(if: $withStarred) {
      nodes {
        nameWithOwner
        url
        latestRelease { tagName name url publishedAt }
      }
    }
  }
  search(query: $search, type: ISSUE, first: 50) @include(if: $withSearch) {
    issueCount
    nodes {
      __typename
      ... on Issue {
        id
        number
        title
        url
        state
        stateReason
        updatedAt
        repository { nameWithOwner }
        labels(first: 20) { nodes { name } }
        comments(last: 1) { totalCount nodes { url createdAt AUTHOR } }
        timelineItems(last: 5, itemTypes: [CLOSED_EVENT, REOPENED_EVENT, LABELED_EVENT, UNLABELED_EVENT]) {
          nodes {
            __typename
            ... on ClosedEvent { actor { login } }
            ... on ReopenedEvent { actor { login } }
            ... on LabeledEvent { actor { login } label { name } }
            ... on UnlabeledEvent { actor { login } label { name } }
          }
        }
      }
      ... on PullRequest {
        id
        number
        title
        url
        state
        merged
        isDraft
        updatedAt
        repository { nameWithOwner }
        labels(first: 20) { nodes { name } }
        comments(last: 1) { totalCount nodes { url createdAt AUTHOR } }
        reviews(last: 1) { totalCount nodes { state url AUTHOR } }
        timelineItems(last: 5, itemTypes: [CLOSED_EVENT, MERGED_EVENT, REOPENED_EVENT, LABELED_EVENT, UNLABELED_EVENT]) {
          nodes {
            __typename
            ... on ClosedEvent { actor { login } }
            ... on MergedEvent { actor { login } }
            ... on ReopenedEvent { actor { login } }
            ... on LabeledEvent { actor { login } label { name } }
            ... on UnlabeledEvent { actor { login } label { name } }
          }
        }
      }
    }
  }
}
"""
).replace("AUTHOR", AUTHOR)


def items_query(items: list[tuple[str, int]]) -> str:
    """Return a query for the title, URL and state of issues/pull requests.

    ``items`` holds (owner/name, number) pairs. Owner and name are passed as
    JSON strings, so they are always quoted correctly.
    """
    repos: dict[str, list[int]] = {}
    for full, number in items:
        repos.setdefault(full, []).append(number)
    parts = []
    for r_index, (full, numbers) in enumerate(repos.items()):
        owner, _, name = full.partition("/")
        fields = " ".join(
            f"i{number}: issueOrPullRequest(number: {int(number)}) {{"
            " __typename ... on Issue { title url }"
            " ... on PullRequest { title url merged } }"
            for number in numbers
        )
        parts.append(
            f"r{r_index}: repository(owner: {json.dumps(owner)},"
            f" name: {json.dumps(name)}) {{ nameWithOwner {fields} }}"
        )
    return "query Items { " + " ".join(parts) + " }"
