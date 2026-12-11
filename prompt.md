ich möchte in diesem projekt drei kleine unabhängige demo apps haben, ansteuern und die ansteuerungen auswerten. 

1. SISIT eine plant_sim, die es erlaubt, grafisch eine anlage aus parametrierbaren vorgefertigten teilen zusammenzusetzen und den betrieb auf allereinfachste weise zu simulieren. 2. SIPROMS eine device_sim, die ein wenig komplexere, aber immer noch sehr einfache physikalische modellierungen nutzt, um ein asset genauer zu simulieren. 3. SIMOS eine app, die es erlaubt in eine simulierte anlage einzugreifen. jede dieser apps soll allein lauffähig sein, aber die formate müssen kompatibel sein. SIPROMS erstellt also assets, die auch in SISIT eingebunden werden können und SIMOS kann über REST APIs in eine laufende SISIT anlage eingreifen. 

Ich möchte in diesem Setup mit den drei apps dann drei arten der interoperabilität vergleichen. A: über REST schnittstellen. B: über MCP server. C: über agentensysteme, wobei jede app einen eigenen agenten erreichbar macht, den die anderen agenten ansprechen können.

ich möchte hinsichtlich funktionalität, performance, fehlerrate und aufwand beim hinzufügen neuer feature vergleichen.


in python und mit flask

alle agenten greifen für das llm auf einen selbst gehosteten llm endpunkt zu. der endpunkt muss konfigurierbar sein. es ist ein openai compatibler endpunkt mit vllm und LiteLLM


du commitest nie selbst, das ist immer Aufgabe des users
