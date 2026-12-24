import { useCrumbs } from "../App";
import { Group, Line } from "../components/form";
import { Page, PageHeader } from "../components/ui";

export default function Billing() {
  useCrumbs([{ label: "Settings", to: "/settings" }, { label: "Costs" }]);
  return (
    <>
      <PageHeader title="What can cost money" description="This copy of Chaantra runs on your own computer. There is no plan and no limit on projects." />
      <Page className="max-w-4xl">
        <Group title="Services you can connect">
          <Line label="YouTube uploads"><p>Free, within Google's normal daily limit</p></Line>
          <Line label="Pexels stock footage"><p>Free</p></Line>
          <Line label="Ollama, an AI on this computer"><p>Free</p></Line>
          <Line label="Claude API, for writing and designing scenes"><p>Paid by use, on your own Anthropic account</p></Line>
        </Group>
      </Page>
    </>
  );
}
