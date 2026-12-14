// The project on GitHub: home page, docs, issues
export const GITHUB_REPOSITORY_URL = 'https://github.com/AndyGura/nfs-resources-converter';

// The page creating a new issue with a label, title and text filled in
export function newGithubIssueUrl(label: 'bug' | 'enhancement', title: string, body: string): string {
  const query = new URLSearchParams({ labels: label, title, body });
  return `${GITHUB_REPOSITORY_URL}/issues/new?${query}`;
}
