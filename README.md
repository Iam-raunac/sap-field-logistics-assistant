# SAP Field Logistics Assistant

A read-only portfolio prototype for an upstream maintenance team. A LangGraph assistant answers work-order questions, and an OpenUI5 workbench lets dispatchers filter the same records. The ABAP source supports separate OData V4 bindings for API consumers and a metadata-driven Fiori Elements preview.

## Run the demo

Requires Python 3.11 or newer. On macOS or Linux, run `bash start-demo.sh`. The script installs dependencies into a local virtual environment and starts the app. To set up manually:

~~~bash
python -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn app.main:app --host 127.0.0.1 --port 8000
~~~

In Windows PowerShell, activate the environment with `.\.venv\Scripts\Activate.ps1`. The app has three entry points:

| Page | What to demo |
| --- | --- |
| [Assistant](http://127.0.0.1:8000/) | Ask about overdue work orders, then expand the query evidence. |
| [OpenUI5 workbench](http://127.0.0.1:8000/workbench/) | Filter by site, overdue status, and priority. The UI uses OpenUI5 from its public CDN. |
| [API docs](http://127.0.0.1:8000/docs) | Try the assistant and workbench endpoints. |

The default demo uses sample OData records with rule-based routing and needs no SAP sign-in or model credentials.

| Ask | Expected result with freshly seeded data |
| --- | --- |
| Show overdue work orders at PAT01 | WO-1001 and WO-1002. The future order and the closed order are excluded. |
| Show the top 1 critical work order | WO-1001. Priority 1 is highest, and ties are sorted by due date and order ID. |
| Look up WO-1004 | A closed order can be retrieved by its ID. |

~~~bash
curl -s http://127.0.0.1:8000/chat \
  -H 'Content-Type: application/json' \
  -d '{"question":"Show overdue work orders at PAT01"}'
~~~

## How it works

~~~mermaid
flowchart TD
  Q["Assistant UI"] --> R["LangGraph and typed tools"]
  W["OpenUI5 workbench"] --> B["FastAPI filter endpoint"]
  R --> O["Shared read-only OData client"]
  B --> O
  O --> M["Local OData fixtures"]
  O --> S["SAP OData V4 Web API"]
  S --> C["ABAP CDS work order view"]
  C --> F["OData V4 UI and Fiori Elements preview"]
~~~

The two tools are `list_active_work_orders` and `lookup_work_order`. Both send read-only requests to the `WorkOrders` entity set. Tools build filters from validated arguments and use a fixed entity set and field list. Active orders are those with `OPEN` or `IN_PROGRESS` status in the seeded dataset. Overdue means `DueDate` is earlier than today. The app displays the first page and flags additional pages when SAP provides an `@odata.nextLink`.

| Setting | Default | Other option |
| --- | --- | --- |
| `ODATA_MODE` | `mock` uses six fictional records through a local OData V4 subset | `sap` sends requests to your published SAP service |
| `AGENT_MODE` | `demo` uses rules for the sample question patterns | `llm` uses a model to select tools and generate their arguments |

### Enable model-based tool calling locally

Install [Ollama](https://ollama.com/download), start it, and download the tool-capable Qwen model:

~~~bash
ollama pull qwen3:4b
export AGENT_MODE=llm
export LLM_PROVIDER=ollama
export OLLAMA_MODEL=qwen3:4b
bash start-demo.sh
~~~

The Qwen model download is about 2.5 GB. Run the PAT01 prompt and look for **LLM tool routing** and the two matching orders. The local mode requires no paid API key. Start with `ODATA_MODE=mock` to validate model routing and switch to SAP after the tenant is ready. [Ollama tool calling](https://docs.ollama.com/capabilities/tool-calling)

For OpenAI, use `AGENT_MODE=llm`, `LLM_PROVIDER=openai`, `OPENAI_API_KEY`, and `OPENAI_MODEL`. OpenAI API usage is billed separately. The model receives the question and tool schemas. Answers show the resulting records directly from the tools. Use fictional data and keep this development app on localhost.

## Deploy the SAP backend

Requires an SAP BTP ABAP environment with Eclipse ABAP Development Tools (ADT) and an account allowed to create and publish development objects. Use a development package and a test tenant. The demo table contains fictional data and uses no CDS access-control role. For a real deployment, review access control and the set of fields exposed.

1. In Eclipse ADT, create an **ABAP Cloud Project** connected to your ABAP instance and choose a development package.
2. Create and activate the following repository objects with the matching ADT wizard. Paste the contents of the corresponding file into each object.

   | ADT object | Name | Source |
   | --- | --- | --- |
   | Database Table | `ZFL_WO` | [zfl_wo.tabl.abap](abap/zfl_wo.tabl.abap) |
   | Data Definition | `ZI_FL_WORKORDER` | [zi_fl_workorder.ddls.asddls](abap/zi_fl_workorder.ddls.asddls) |
   | Service Definition | `ZUI_FL_WORKORDER` | [zui_fl_workorder.srvd.srvdsrv](abap/zui_fl_workorder.srvd.srvdsrv) |
   | Metadata Extension | `ZI_FL_WORKORDER` | [zi_fl_workorder.ddlx.asddlxs](abap/zi_fl_workorder.ddlx.asddlxs) |
   | ABAP Class | `ZCL_FL_SEED` | [zcl_fl_seed.clas.abap](abap/zcl_fl_seed.clas.abap) |

3. Run `ZCL_FL_SEED` as an ABAP Application (Console). It upserts six synthetic work orders with reserved IDs WO-1001 through WO-1006. Run it again to refresh dates in the demo table.
4. Create a Service Binding named `ZFL_WO_API_V4` for `ZUI_FL_WORKORDER`. Select **OData V4 - Web API**, activate the binding, and publish it. This is a read-only RAP service exposure based on the CDS view. Its contract uses `WorkOrders` for the entity set and `DueDate` as `Edm.Date`.
5. For a Fiori Elements preview, create a second binding named `ZFL_WO_UI_V4` on the same service definition using **OData V4 - UI**. Activate and publish it, then select **WorkOrders → Preview**. Run the list report if it opens with an empty table. Check the Site, Status, Priority and Due Date filters and open a row to inspect the object page.
6. For a Python client outside ADT, set up inbound communication for the Web API binding on your tenant. Create the inbound communication scenario and arrangement and configure an approved authentication method. Copy the external service root from the arrangement. Verify that the external service returns its service document and `$metadata`. Confirm that metadata contains `WorkOrders`, `DueDate` (`Edm.Date`), and `Priority` (`Edm.Int32`). See the remote consumption guide below for the tenant steps.
7. Export `ODATA_MODE=sap` and set `SAP_ODATA_ROOT` to the HTTPS service root, ending before `/WorkOrders` or `/$metadata`. Set `SAP_ODATA_USERNAME` and `SAP_ODATA_PASSWORD` for a Basic-auth communication user, or set `SAP_ODATA_BEARER_TOKEN` to a valid access token when your setup supports bearer authentication. Supply credentials through your local environment or approved secret store.
8. Restart the app. With a fresh seed, run the PAT01 question again and check that the response shows `sap_odata` and returns WO-1001 and WO-1002. Set `AGENT_MODE=llm` with your model configuration to exercise the full model-to-SAP flow.

SAP's shared ABAP trial supports developing the ABAP objects and previewing the UI. The remote Python connection requires a tenant with permission to create the inbound Communication Arrangement. [SAP's trial exercise](https://github.com/SAP-samples/abap-platform-rap-opensap/blob/main/week5/unit7.md)

Use the authentication method configured by your tenant. A 401 or 403 means the tenant rejected authentication or authorization. A 404 often means the URL is missing the binding's service/version path or points to the wrong service.

## Verify the complete project

The direct OData check validates the entity set and property types, then runs the same overdue-order query as the assistant. Refresh the six demo records by running the seed class immediately before the verification.

~~~bash
python -m app.verify
python -m app.verify --app-url http://127.0.0.1:8000
python -m app.verify --app-url http://127.0.0.1:8000 --require-llm
~~~

Run the commands with the same SAP environment variables as the server. Use the second command once the assistant is running with SAP and the third once model routing is enabled. The checks print the source and the routing mode. If a step fails, its output identifies the stage to diagnose.

~~~bash
python -m unittest discover -s tests -v
~~~

The 15 automated tests cover tool routing, OData filters and response handling, workbench routes, metadata validation, and the model tool-call protocol with a simulated endpoint. The OpenUI5 filters were also exercised in a browser at mobile width. The included ABAP artifacts still need tenant-side activation. The real Ollama model and live SAP endpoint require external setup before their end-to-end runs.

For a portfolio demo, capture the SAP tenant's published service metadata, the Fiori Elements list report, and the verification output from the running assistant. Keep credentials out of recordings.

## SAP references

- [Create an ABAP Cloud Project](https://developers.sap.com/tutorials/abap-environment-create-abap-cloud-project)
- [Create a read-only OData service](https://help.sap.com/docs/abap-cloud/abap-rap/creating-odata-service)
- [Publish an OData service for remote consumption](https://developers.sap.com/tutorials/abap-environment-a4c-inbound-communication)
- [Design the Fiori Elements UI with CDS annotations](https://help.sap.com/docs/abap-cloud/abap-rap/designing-user-interface-for-fiori-elements-app)
- [LangGraph ToolNode reference](https://reference.langchain.com/python/langgraph.prebuilt/tool_node)
