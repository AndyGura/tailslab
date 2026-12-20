// The project on GitHub: home page, issues
export const GITHUB_REPOSITORY_URL = 'https://github.com/AndyGura/tailslab';

// The file specs website (GitHub Pages, generate_docs_site.py)
export const DOCS_SITE_URL = 'https://andygura.github.io/tailslab/';

// The page creating a new issue with a label, title and text filled in
export function newGithubIssueUrl(label: 'bug' | 'enhancement', title: string, body: string): string {
  const query = new URLSearchParams({ labels: label, title, body });
  return `${GITHUB_REPOSITORY_URL}/issues/new?${query}`;
}
