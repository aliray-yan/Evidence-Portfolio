export default function LoadError({ what }) {
  return (
    <p role="alert" className="rounded-md border border-red-200 p-4 text-sm text-red-700 dark:border-red-500/30 dark:text-red-300">
      Could not load {what}. Reload the page to try again.
    </p>
  );
}
