import ExternalLegalFetch from './ExternalLegalFetch';
import './research.css';

export default function ResearchPage() {
  return (
    <section className="research-page">
      <h1>法律检索</h1>
      <ExternalLegalFetch />
    </section>
  );
}
