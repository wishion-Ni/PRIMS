# DS-12 final R1 engineering plan — candidate (DS-12-P01, revised DS-12-P02)

Status: **candidate for final bounded delta confirmation (DS-12-P02 closes the DS-12-R01 "PASS WITH BOUNDED CONDITIONS" conditions; §15). Not accepted.** DS-12 remains `proposed`; ADR-0007 remains `candidate`. This plan authorizes no product implementation, task claim, dispatch, dependency installation, provider call, real data, spending, backup/restore/migration operation, host change or main integration. It is bounded engineering planning, not a logical architecture audit; it reopens no A–E historical claim and changes no accepted specialist contract. The one proposed logical change is the narrow DS-10 §5.6 `base` encoding amendment (PIN-01), committed separately and not accepted.

Companions: `architecture/DS12_TECHNOLOGY_DECISION.md` (stack, ADR-0007 candidate text), `architecture/DS12_PHYSICAL_STORE_CONTRACT.md` (tables, keys, transactions), `development/R1_IMPLEMENTATION_PACKAGES.md` (WP01–WP06).

## 0. Baseline

| Item | Value |
|---|---|
| Repository | public PRIMS repository, remote `origin` |
| Planning branch | `task/DS-12-A02-final-r1-plan`, created from exact accepted main |
| Accepted main (base) | `9acb4c3fe824d5546b9ad707990be79fe8267352` (limited R1 design acceptance) |
| Accepted design content | `9538dd03c712c257542000ca0a70e083682a7138` (ancestor of base; `9538dd0..9acb4c3` changes only the ADR/task registries, `development/R1_DESIGN_ACCEPTANCE.md` and `tests/test_context.py`) |
| Integrated exploration tree (evidence, not accepted) | `67eaa14495d1d5ad8f9ee50915dfbc734ea204d0` = `9acb4c3:experiments/ds12` (B-F02 tree `f3524f2` plus the B-R02 evidence count fix) |
| Readiness check | `context.py check DS-12 --phase final_r1_plan` → exit 0, `{"task":"DS-12","state":"proposed","phase":"final_r1_plan","holds":[],"authorization":"not assessed"}` |
| Packet | `context.py build DS-12` → 100,829 UTF-8 bytes, "no truncation"; helper source evidence pinned to `9acb4c3` |
| P01 planning head (P02 start) | `99861482d28eb994f7f71b979509879f87e92dba` |
| Proposed DS-10 amendment (P02, not accepted) | `9779309cb0d7e08079db1dfdb7dee1fd1a92721e`: only `architecture/DS10_R1_MINIMUM_CONTRACT.md` (§0, §3.5, §5.2, new §5.6, §10, §12) |

Zero holds and the packet are a **locator**, not retrieval completeness (GI01); §1 records the retrieval actually performed.

## 1. GI01 source retrieval evidence

### 1.1 Method

- **Fingerprints:** for every mandatory source the plan author computed `git rev-parse <commit>:<path>` and SHA-256 of the committed blob bytes at the pinned commit (table §1.3). The helper's committed-source evidence covers 33 sources at `9acb4c3`; all 32 that overlap with this table match blob ID and committed SHA-256 exactly (32/32; the 33rd is `context/index.json`, a generated locator not used here). Design sources are identical at `9538dd0` and `9acb4c3` (verified for the contracts used; only four bookkeeping paths differ).
- **Read directly in full by the plan author:** AGENTS.md; governance WORKFLOW, RESOURCE_POLICY, PUBLICATION_POLICY; knowledge/LESSONS; PROJECT_SCOPE; IMPLEMENTATION_CORE_CONTRACT (C1 and locator); ENGINEERING_IMPLEMENTATION_CONTRACT (A3); RESILIENCE_IMPLEMENTATION_CONTRACT (A4); RESEARCH_WORKFLOW_ACCEPTANCE (A2, §8 ledger, §9); DS03_DS11_R1_IMPLEMENTATION_PROJECTION; DS03_DS11_R1_AI_DELIVERY_AMENDMENT; DS03_DS11_I12_COMPATIBILITY; `development/R1_DESIGN_ACCEPTANCE.md` and the ADR and task registries at `9acb4c3` (every final_r1_plan ADR decision text, ADR-0010 included); exploration README, EVIDENCE (identity, commands, limitations, outstanding evidence) and `schema.py`/service surface; DS02_ACCEPTANCE_BASELINE §§2, 4 (gate routes); SCIENTIFIC_WORKFLOW_STRESS_TEST rows S01/S05/S07/S11 (the DS-12 reference rows).
- **Read in full by six parallel read-only reader agents** from the pinned blobs (`git show 9538dd0:<path>`), each reporting complete line coverage and section headings, with structured clause extraction: DS-02 core/identity/temporal/relation/assertion-evidence/data-semantics (§§1–15)/integrated review; DS-02 capture-admission and version-authority plus CORE_CONTRACT_AMENDMENTS and DS-09; DS-10 (all 1,536 lines); DS-04, DS-05, DS-07; DS-11 local store writer, backup/recovery/migration, authority domains, realm/node; DS-03 file identity, intake reconciliation, preservation lifecycle, human file lifecycle, adaptive file evidence, storage alternatives and SCIENTIFIC_STORAGE_ALTERNATIVES. These are **delegated extractions**: binding planning decisions were spot-verified by the plan author against the pinned text (for example DS-10 lines 463, 1058, 1107, 1287 and 1526 behind PIN-01; DS-04 §3.9 conflict key; DS-10 §2.8 cf01). A reviewer should treat any unverified paraphrase as a locator and check the pinned clause.
- **Not read and not relied upon:** audit reports R1–R4 and their remediation records, DS03_DS11 audit/closeout/handoff records, USER_INTENT (on-demand only). No planning decision here depends on them.
- **Accepted vs proposed locators (P02).** Every design clause cited as accepted is located at `9538dd0` (rows marked `9538dd0`). The only proposed logical text is DS-10 §5.6 and the rows that reference it, located at `9779309` (row marked `9779309`, scope "proposed"). A citation of "DS-10 §5.6", "V1-P13" or "V1-N29" is always to the proposed amendment; every other DS-10 citation is to the accepted text, which the amendment leaves byte-identical outside the listed hunks.
- **Status labels.** Several pinned design texts still describe themselves as "candidate"; their limited design acceptance is recorded in `development/R1_DESIGN_ACCEPTANCE.md` at `9acb4c3` (tasks DS-03/04/05/07/09/10/11; ADRs 0001–0005, 0008–0011 limited), which governs over the self-description.

### 1.2 Applicability

All design sources: applicable at `9538dd0` as limited R1 *design* acceptance; no implementation authority. ADR-0006 (accepted at its DS-02 baseline) and ADR-0012 (governance) apply unchanged. ADR-0007: candidate, decided with this plan. DS-06, DS-08, full DS-10 and R2/R3 designs: not inputs (packet note; DS02_ACCEPTANCE_BASELINE §5). Exploration tree: synthetic evidence, implementer-reported plus historical independent review (§10), not an R1 interface.

### 1.3 Fingerprint table

| Path | Revision | Blob OID | SHA-256 (committed bytes) | Bytes | Scope of use |
|---|---|---|---|---|---|
| `AGENTS.md` | `9538dd0` | `e3123137036fdae78495a3d196464179c8e28383` | `64af8dcab8cf46cd50681aed62996e8780fbaa84e52ea1459b909fe79021bb91` | 3035 | entry rules; read in full |
| `governance/WORKFLOW.md` | `9538dd0` | `70cbecb3922c8bc0ba5f803790cb944aa2a67d48` | `d20fafdb02a69f2cb8538ae21485a9aa7dcece3cd8f74b46ea730f9dabb10555` | 8881 | governance; read in full |
| `governance/RESOURCE_POLICY.md` | `9538dd0` | `48d35d832a3d5ab3675a203e1112ab4c090d79ea` | `abed122cca872a9db1870bd9e578a34d34bb32ff89432013355a371e0ecfd066` | 3158 | governance; read in full |
| `governance/PUBLICATION_POLICY.md` | `9538dd0` | `88bde923b84111d9662c4a9cde5f4848348c6eaa` | `78a6351596800e10863454fc42c6d9cda98963f3109a91695e60ec2cee0eeb6c` | 1794 | governance; read in full |
| `governance/USER_INTENT.md` | `9538dd0` | `6854e5b56e450b8b6d89e0794851d6d65e09bfb2` | `6e6e38f75adc881041e436da2fa6e053da88aaeeb8a70573f53bac67f6d6e949` | 6313 | fingerprinted; on-demand, not relied upon |
| `governance/requirements.json` | `9538dd0` | `efe30130c1a3edbc01ec6cffb37a7dc31e9c90da` | `0344e7ebbf98fcf704d66485ccd084d83b40a9b440b70387ae1201f8815f78f4` | 18451 | requirement IDs for gate/RV mapping |
| `knowledge/LESSONS.md` | `9538dd0` | `f8ed07c72280215f00d08ce87b98494786c6ef83` | `cdb55ea64d08df438b73cb06615e25554dc35b27962120c32b0519ce57d2a2a4` | 3196 | governance; read in full |
| `architecture/PROJECT_SCOPE.md` | `9538dd0` | `fc0806e040f4cf3cd8a4c03a5c8dbe60eaac28e6` | `83686c2e5e2c7b43ddbe81f293a6a3ae3e18c9a5e9a950a1083bf260e90c9587` | 14378 | mission and six gates; read in full |
| `architecture/IMPLEMENTATION_CORE_CONTRACT.md` | `9538dd0` | `7a2cce1e0e76c56448433f667f71d556ef4e66f7` | `7d230cf2a1a43145d0e8ba939218853e7ce3da8c29183e127efba90402c39047` | 9414 | implementation contract; read in full |
| `architecture/ENGINEERING_IMPLEMENTATION_CONTRACT.md` | `9538dd0` | `e3d0d30e063c407da85d1f023c819d307bd2dfe4` | `071c1991205119a266fec88814c26a61e87b7c9ef3f91845cb00713c8fa2db95` | 7858 | implementation contract; read in full |
| `architecture/RESILIENCE_IMPLEMENTATION_CONTRACT.md` | `9538dd0` | `dee775659c14a8b3acaa9b631f3d91cc01d6b7e0` | `71fb8142c51ea2d2c3c73fcddedb4ac0c9d6d0b6085e6cf9737cd6b6a8f67992` | 14477 | implementation contract; read in full |
| `architecture/RESEARCH_WORKFLOW_ACCEPTANCE.md` | `9538dd0` | `3cb1135ee5aaa6365719b565f62d6d559e251869` | `1f18d963006f846d25f987cfd61d6725cd7bcf3bc826d7994f0cb10fd82f8795` | 16164 | A2 contract; read in full |
| `architecture/CORE_CONTRACT_AMENDMENTS.md` | `9538dd0` | `7be953c4d0961994731aa31d03d36cbaeeafceca` | `3801b646831ae18bf7c67cba1623aa3468a4b90ab90da8b864b10cfb8841774a` | 6943 | amendments A1-05..10; delegated full read |
| `architecture/DS02_ACCEPTANCE_BASELINE.md` | `9538dd0` | `e4ee024f72cb65aaafd5333337995042f94e9ee8` | `d043159aa79ca543ae9e4322fb9f4d533b345acd8fc49d2faf9d6edb513c50c6` | 14520 | §§2, 4–5 gate routes and precedence read; rest fingerprinted |
| `architecture/DS02_CORE_MODEL.md` | `9538dd0` | `b0f3c6decaf30b68ae62ca096c565080cdfff6d1` | `f3c98f2fd3c2b7541d6f744d4f166125fa5c4aba8fa591a86b8f3c5ac60b2f3d` | 11973 | DS-02 contract; delegated full read |
| `architecture/DS02_IDENTITY.md` | `9538dd0` | `b32bc19ba8392f404330d0d606ffb77bd301c0db` | `ef90a588a040bef42382a2dc66a54d7690cd51cfffe530158992f8941c32d50b` | 24914 | DS-02 contract; delegated full read |
| `architecture/DS02_TEMPORAL_MODEL.md` | `9538dd0` | `80ac11980b9d9882aa5857173085bc722c35c978` | `bf487e93936a37ed806eedd3747edd8a42231d3e4f62557f539ec84a486b1ff9` | 43576 | DS-02 contract; delegated full read |
| `architecture/DS02_RELATION_MODEL.md` | `9538dd0` | `a05db829c1d488580a6f294e028c7d493d9fc477` | `384dbabd200bc31152643c3b97a849297a85769051c25e1ce1706fdd91ba9b1a` | 28764 | DS-02 contract; delegated full read |
| `architecture/DS02_ASSERTION_EVIDENCE.md` | `9538dd0` | `482aeb1dbd147726448c39b61b49b53e2c75be26` | `1d5e6405adb5a3553ae0dd9e3c654e6951c812ca27a08ee1f2ef1044e3b01df8` | 19583 | DS-02 contract; delegated full read |
| `architecture/DS02_DATA_SEMANTICS.md` | `9538dd0` | `3cc519a7063a96717a08db0d40d3cda53338233b` | `3dce97713cb5cd154147b500ba7f62d40319a12d817fd322720734ad61a52e0c` | 90465 | DS-02 contract; delegated full read |
| `architecture/DS02_CAPTURE_ADMISSION.md` | `9538dd0` | `305a1f41d4c4b586d9c1313a0b75be883ce1bca2` | `35afbc91f936ec58ce819f14342c47eeeff2510c4483a6520bea0c3a50b1ce5e` | 18765 | DS-02 contract; delegated full read |
| `architecture/DS02_VERSION_AUTHORITY.md` | `9538dd0` | `07c1c93874c5d85eba3a39ace3d44db9e97e7a2f` | `ccfe8bc6a6d41026a73f5df3634483660a2596364daf47dc8d8c5f94364a4cd1` | 31457 | DS-02 contract; delegated full read |
| `architecture/DS02_INTEGRATED_REVIEW.md` | `9538dd0` | `271360572c453173f0793c18b6f9a57106f89586` | `471dce4ee82df54069b6b1844778dd86978a858f888cffbfa57b71e03c3b0dfe` | 18455 | DS-02 contract; delegated full read |
| `architecture/SCIENTIFIC_STORAGE_ALTERNATIVES.md` | `9538dd0` | `299a2f738ccddce2cc6ab0e9e416d18bfc6c8434` | `4aeafff000459b57f3085f1f5f09b41fcf8530a182c17daa98cdb91dc28ec76b` | 10297 | storage alternatives evidence; delegated full read |
| `architecture/SCIENTIFIC_WORKFLOW_STRESS_TEST.md` | `9538dd0` | `b29038d03a4135f944f8fc4efb75096bdb3fa7c8` | `ae3733a20d4573139b1393204e50235b5aba1ff3016ce4f04602948722a20eb7` | 9592 | reference rows S01/S05/S07/S11 read |
| `architecture/DS03_FILE_IDENTITY.md` | `9538dd0` | `ad7924eff780e1ab6623b472506c0dc471605c2b` | `c8686bc49130392e2c9da062e62730f49add76cf2bb0151a0228985a091416a8` | 15202 | DS-03 contract; delegated full read |
| `architecture/DS03_INTAKE_RECONCILIATION.md` | `9538dd0` | `062fc159832542618b479d00f94ced9878457d1c` | `7bbcd60058865369e2ddac9a31df6a9ec8aaa9e6e15cc4d2b8049384cfaade95` | 23170 | DS-03 contract; delegated full read |
| `architecture/DS03_PRESERVATION_LIFECYCLE.md` | `9538dd0` | `9d073ab647268f7fed9c814e0993ae8671d5e498` | `56b9d3aa676e690468fe6700b9efe580c8c563d049c87f0689b7b75cb6bb7405` | 24972 | DS-03 contract; delegated full read |
| `architecture/DS03_HUMAN_FILE_LIFECYCLE.md` | `9538dd0` | `1b1634c4233607a57eb4bf785014843efe2a36b4` | `c28d3a6a06af0fefd639eac47deb4c13bc5c43cf3dcf54487d6a23511f26f128` | 8769 | DS-03 contract; delegated full read |
| `architecture/DS03_ADAPTIVE_FILE_EVIDENCE.md` | `9538dd0` | `33028382050e3cce37017b1aca9e6d9894eda820` | `23bee7eb66985b27cd5e036d4f03fca90ddab632863ec69a2a449dc1b654de5b` | 7070 | DS-03 contract; delegated full read |
| `architecture/DS03_STORAGE_ALTERNATIVES.md` | `9538dd0` | `a056415361e269e6b33e22145d131e1732849d0e` | `539d75b6e4fe74fc72216971e681166c438e2072b98d7616dae70a490e0704bf` | 16335 | DS-03 contract; delegated full read |
| `architecture/DS03_DS11_R1_IMPLEMENTATION_PROJECTION.md` | `9538dd0` | `c90081f8b898627121c28f48ec54cab300721f17` | `86426db889d8870daaa170ff39996aeb64ba51f2f59bca4ece6d6c1e00d53998` | 30802 | projection/AI amendment/I12; read in full |
| `architecture/DS03_DS11_I12_COMPATIBILITY.md` | `9538dd0` | `13693154449153fc9d28b1333ed4c9b332ba0df8` | `26fb92afd3b1bcee55be2b8a0f9ec2b5b4a01ddcf2efcbd35e72f28735185681` | 7939 | projection/AI amendment/I12; read in full |
| `architecture/DS03_DS11_R1_AI_DELIVERY_AMENDMENT.md` | `9538dd0` | `bc21c14758ba5d81c6ef1a5b7d0c94a5902f50bf` | `6b495dc7e5c48cc77403eafb3ed3cd719dc321cb5d01b41b45aeb21e3dc74334` | 9665 | projection/AI amendment/I12; read in full |
| `architecture/DS04_R1_MINIMUM_CONTRACT.md` | `9538dd0` | `603c046bd811859d297311ab7361da9c289b0256` | `b0ac4b83bdeaa1f796761af4d31c42496f4e2f1aceb8612a532d695a090f3e65` | 61105 | DS-04/05/07 minimum; delegated full read |
| `architecture/DS05_R1_MINIMUM_CONTRACT.md` | `9538dd0` | `0d13956a98e63b707ddd21874c72e09110a7379c` | `82fd02dfcb307065c16b66f5bbc748c560ae47c8a02cd9d497d92203a9dfd164` | 44005 | DS-04/05/07 minimum; delegated full read |
| `architecture/DS07_R1_MINIMUM_CONTRACT.md` | `9538dd0` | `68da74ff589baa461f9463b82a947ddbd042b85f` | `d5f27896d5419fe8bfd2908f2961d8471218163b75256255a978b3babb193ab5` | 40821 | DS-04/05/07 minimum; delegated full read |
| `architecture/DS09_R1_MINIMUM_CONTRACT.md` | `9538dd0` | `0fc4dff6cbe0bc26ebe468e347fee17befe89d3c` | `d085748bd39f89e5cd25b9dee1896bc1957c96cd4271ea019c93dbd6b657b284` | 47252 | DS-09 minimum; delegated full read |
| `architecture/DS10_R1_MINIMUM_CONTRACT.md` | `9538dd0` | `5c7759f6db632575d7fca16eb3ad4d324df545be` | `a031c8a6dbcfdd481cfe5d334c08019fdfa584cfad06a7828a99c1498ea62acf` | 116265 | DS-10 V1 (accepted); delegated full read + spot verification |
| `architecture/DS10_R1_MINIMUM_CONTRACT.md` | `9779309` | `005c9423c953ae2601f537e8ffcfeee7062edb2a` | `e1e12ac20182534277df3df23d11e396ba8e6be3561eb1e2f87ae1c5f6d6c0fc` | 131164 | **proposed** PIN-01 amendment (§5.6, V1-P13, V1-N29); not accepted |
| `architecture/DS11_LOCAL_STORE_WRITER.md` | `9538dd0` | `baf5b3db92ea15372966c8221fad914a7dcbda0a` | `68cc17208d4cd1c7a5a22533746912ce3f4dfef47beeade053eceb92fc59c40f` | 24538 | DS-11 contract; delegated full read |
| `architecture/DS11_BACKUP_RECOVERY_MIGRATION.md` | `9538dd0` | `f9ee353a2e5521bf7d825388ce5ff694fa19d442` | `27a3703e02ab8c9a9cdb466447eedaa590c26611bf355f3f9362978d523d355c` | 32255 | DS-11 contract; delegated full read |
| `architecture/DS11_AUTHORITY_DOMAINS.md` | `9538dd0` | `524592ac6cd1a6d78841b86d366a76edce352a3c` | `ab7c530a22b71f3e947cb90c690b942cf4067ad78b3749c60a7b28510923a704` | 26917 | DS-11 contract; delegated full read |
| `architecture/DS11_REALM_NODE_COMMUNICATION.md` | `9538dd0` | `bd5b69d67183d2120a9b917f2853fedcf37f011f` | `f5a0c78cda93a5f435d3dc9291661e4db43f8f4b790e78bab2ce446ac4076532` | 21218 | DS-11 contract; delegated full read |
| `development/R1_INTEGRATION_CANDIDATE.md` | `9538dd0` | `904573fa08fe3b94f81137b279c091f507328641` | `a38cae7f2345e5345cd18fc546db80faea2829242718a6391c19293c325a6b2c` | 24790 | integration evidence (I-R01) for E-R01 provenance |
| `development/R1_DESIGN_ACCEPTANCE.md` | `9acb4c3` | `fd306b8eb94bd844b163a1c42ce0958240d6be6a` | `8e73577b3d8baf6e0a7ea2bee2f5c1ef70ccbe1814357aa474e4ff2d50a367c6` | 10492 | acceptance scope, V1-P11/E-R01 dispositions; read in full |
| `architecture/decisions/registry.json` | `9acb4c3` | `22a3b9bf68ea89572db9e2c58f96b4851b63a8ec` | `8d68aaf29f756022f36fdc6cfc02ca547a72da508ce4f5f94568f6e09d6f0f65` | 9298 | ADR texts and states (ADR-0001..0012); read in full |
| `tasks/registry.json` | `9acb4c3` | `0c7efcd42a08190b007611061c768d70ed7b18e6` | `fca03029512d99f6e2f622357ece9b364185b23ee36e6f4c3beb56820cac0906` | 178009 | DS-12 phase requirements and task states; read |
| `experiments/ds12/README.md` | tree `67eaa14` | `5822a0d4b98cf30df0eb60183b864a149bbab3ed` | `7aa5ec99f3797293891b0584e820435683a45042cf628c55a025d30aec56d1f1` | 11142 | exploration evidence; reuse matrix |
| `experiments/ds12/EVIDENCE.md` | tree `67eaa14` | `984c28c7443e19b073326202ffa74ca7e84e8a99` | `c337942b128c1a8b6f4b85b8059f95e7b514b5f29b5dc7ed73714c26df0d8ac5` | 47162 | exploration evidence; reuse matrix |
| `experiments/ds12/prims_ds12/schema.py` | tree `67eaa14` | `b26c23267b98bafbb88b46ca1395fe86fffc68c1` | `1c00b14f5386487ab0ed433400bcfc784b64ebd0a6df619544dafdb1238e6dfe` | 7162 | exploration evidence; reuse matrix |
| `experiments/ds12/prims_ds12/service.py` | tree `67eaa14` | `6b59d1b455b4b4710c598c7e6f884a464a02d973` | `8ca1a71637547cd0736ff142075787e8d1cd40a1e164dd9629eccb395ed3ba0b` | 55934 | exploration evidence; reuse matrix |
| `experiments/ds12/prims_ds12/proposal.py` | tree `67eaa14` | `b00f5314a788b57e69e2c4da5aa4ce59e189a4d3` | `be469026614d9e8f3a46c578c4495bc6e561574b269053d5aa14f4401ad399ba` | 14692 | exploration evidence; reuse matrix |
| `experiments/ds12/prims_ds12/canonical.py` | tree `67eaa14` | `d535cb02adcaf58f2e14afbc451dfdbe29e83e04` | `71b073a757c90de25c91912bcc6ef56b36011f8bfdd25d8de0a59d6053601f23` | 5017 | exploration evidence; reuse matrix |
| `experiments/ds12/prims_ds12/store.py` | tree `67eaa14` | `83b67eded2a4a8f66eeb7e15951da5f13e563d0e` | `43e336c0c004d81acc29e02edd811f68660daf6846a048c227a2d6b929829e70` | 10942 | exploration evidence; reuse matrix |
| `experiments/ds12/prims_ds12/recovery.py` | tree `67eaa14` | `3e86438a3e3eaaf2b4a9e181db261239f3af9b9c` | `a100b00fb3a76bef7f07f0bb4aed84f0828588c6d15b3254a54b1a1b795bd101` | 20473 | exploration evidence; reuse matrix |
| `experiments/ds12/prims_ds12/native.py` | tree `67eaa14` | `1fb6881c6a4820d4f2562d7e6ab6ba19fa208505` | `2208768f2377268c467fa4f114834fd90275f1eef9a0b9faf7960c99819e3c2e` | 9192 | exploration evidence; reuse matrix |
| `experiments/ds12/prims_ds12/ui_tk.py` | tree `67eaa14` | `00ef6c75ad2a323173240a881dd5e3cde9c44b6b` | `f397432d6e8f123a1fcdc8195a1b9aea30aa9a98dfdb48787b4914d192e3e44f` | 20941 | exploration evidence; reuse matrix |
| `experiments/ds12/prims_ds12/diagnostics.py` | tree `67eaa14` | `c15a4241798128a57fbc88fdd2fafacbf0c7c961` | `b1772eb4ca3b58c4a78005c7d9187b63ae2d090c48f4cac1f4e1290bef7c769a` | 19434 | exploration evidence; reuse matrix |
| `experiments/ds12/prims_ds12/cli.py` | tree `67eaa14` | `54d39a58d979aa40295cdac9bda3a460d372e7ec` | `b1e0ef6c333b6744bc65eb0afcb7ec808d87dfe92b4b0ea94cda199d11959079` | 15703 | exploration evidence; reuse matrix |
| `experiments/ds12/prims_ds12/fixture_model.py` | tree `67eaa14` | `62e5e2f0b848230bcb593a82aeafd65f68b7c2f9` | `46fce46cfd62b8b568f098cd8df5a3f77a4fc84780573e53bc3ec045df9fd177` | 3183 | exploration evidence; reuse matrix |

61 rows (60 sources; DS-10 appears twice). "Revision" `9538dd0` = accepted design content; `9acb4c3` = acceptance records; `9779309` = proposed DS-10 amendment (P02); tree `67eaa14` = integrated exploration tree (not accepted).

## 2. Decisions in one page

| Area | Decision (candidate) | Where |
|---|---|---|
| Stack | CPython 3.12, stdlib-only core; smallest appropriate dependency set; SQLite (STRICT, WAL, FULL sync, one writer), native files; PySide6 Qt Widgets formal R1 UI conditional on O-2 + spike S-UI1; Tk/ttk debug, validation and bounded fallback | Technology decision §§1, 4–5 |
| Store | One typed hybrid kernel; references as rows; domain-consistent composite keys; catalog membership; per-field evidence with exact wire enums; transition-identity interval table; operation states with receipt-completes-operation; lineage retirement and successor lineages; independent restore authority | Store contract |
| AI | One provider-neutral interface; integrated HTTPS adapter preferred for daily use and developed first with in-process stubs; manual bridge for genuine synthetic validation and fallback; activation only after O-1 | §4 |
| Delivery | Four evidence levels and four prerequisite classes kept separate; minimal I-1 interfaces; 24–48 h synthetic slice; seven-day figure is an objective, re-estimated from actual active effort at the slice | §§5–7 |
| Resources | Prefer available subscription-backed Claude capacity; DeepSeek and Codex by actual capability, cost and availability; no fixed quotas, no unattended dispatch, no added spending | §5.5 |
| Gates | Six existing gates mapped to exact tests, owners and approval points; no seventh gate | §8 |
| Packages | WP01–WP06, single owner of schema/migrations/service interfaces (WP01) | Packages document |

## 3. Exploration reuse matrix

Classification: **reuse** (unchanged code or pattern), **adapt** (port with stated changes), **redesign** (keep tests/lessons, rewrite structure), **exploration-only** (never in product), **defer**. Exploration code is copied into the product tree by the owning package with its tests; the exploration tree stays frozen evidence.

| Module (tree `67eaa14`) | Class | What carries over | Required change | Package |
|---|---|---|---|---|
| `canonical.py` | adapt | strict bounded parser (duplicate keys, NaN, digit-count-before-int, ±2^53, surrogates), canonical JSON | implement exact `prims.canonical/python-sorted-json/1` and domain-separated `digest(domain, value)`; pass DS-10 §3.4 vectors and all §3.5 fixture digests byte-exactly | WP01 |
| `schema.py` | redesign | STRICT tables, `commit_log`, `created_seq` pattern | replaced by the store contract (lineage, designation, catalog, revisions, relations, field evidence, operations/receipts, approvals, file evidence, migrations) | WP01 |
| `store.py` | adapt | genesis, OS sidecar lock, descriptor, identity, fault-injection hooks, Git-checkout refusal | add lineage/designation, setup intent file, open checks, `BEGIN IMMEDIATE` writer admission with identity recheck, DEV/real separation | WP01 |
| `service.py` | redesign | actor-bound calls, generic `not_found_or_denied`, typed argument checks (`require_text`, `check_int`, limits), capture-first ordering, receipt replay | split into capture, records, candidates, request, review, admission, query, authority modules over one service facade; in-transaction `authorize`; operation table for every mutation | WP01 (facade, capture, records, authority, query), WP02, WP03 |
| `proposal.py` | adapt | rejected-vs-held split, shared `object_field_problems` for AI and manual paths | full V1 envelope (two operations, typed `Qty`/`TimeExpr`/`Unknown`/`Ref`, `field_evidence`, anchors, trusted context, unknown-slot rules), DS-10 error namespaces and actionability | WP02 |
| `fixture_model.py` | exploration-only (DEV) | deterministic inert proposals | allowed only as `dev_fixture` route in DEV-flagged stores; never RV-04 evidence | WP02 tests |
| `native.py` | adapt | non-copying reference, lexical + per-component reparse checks, envelope refusals | root bindings, location observations with separate axes, handle-based verification where available, bounded/cancelable hashing, effect intents, managed-byte finalize | WP04 |
| `recovery.py` | adapt | online backup API, manifest + marker, strict restore inspection, fixed member path, semantic fingerprint | independent destination, full semantic verification (§14 of store contract), approval suspension, lineage, promotion and handoff, migration staging | WP05 |
| `diagnostics.py` | reuse (minor adapt) | JSON Lines, allowlisted fields, no sensitive values, sink failure handling | event names for new services, product log location and retention, build stamp | WP01 |
| `cli.py` | adapt | thin driver, typed attribute flags | developer/ops CLI only (genesis, status, backup, restore-inspect, export, fault harness) calling the facade; not the user UI | WP01 (WP05 commands reach it through the facade) |
| `ui_tk.py` | redesign | screen set (Stream, Review, Records, System), static UI-boundary test, surrogate-pair join, sanitized callback errors | becomes the Tk debug/validation UI and bounded fallback; the product screens are built in PySide6 if activated (technology §5); both use the service worker thread, paged models and pending/held/unknown states | WP06 |
| `tests/` (156) | adapt | negative sweeps, real-process smoke, confinement, fault injection, canary diagnostics | retarget to new APIs; keep every B-F02 regression as a product test | each package |
| `fixtures/synthetic_scenario.json` | replace | — | DS-10 §2.5/§2.8 fixtures, DS-04/05/07 examples A–D, DS-09 §3.4 | WP02–WP04 |

### 3.1 Explicit gap resolutions

| Gap | Resolution | Package / test |
|---|---|---|
| Durable capture idempotency | `operation` table with DS-09 §3.3 scope; capture + source + receipt in one transaction | WP01; N-S02..04 |
| Multiple historical candidate revisions | (`object_id`,`revision`) rows in `request_candidate`/`group_pin`/`approval_pin`; `base` digest form per proposed DS-10 §5.6 | WP02/WP03; V1-P13, V1-N29, CS-1 |
| Current authority | in-transaction `authorize` over `domain_policy`/`grant_`; restore uses independent evidence only | WP01, WP05; V1-N13, N-S17/18 |
| Review generations | `review_generation` | WP03; Scenario B |
| Rejected-group reopen | partial-unique rejection + `reopen_group` | WP03; V1-N05, N-S11 |
| Consumed approvals | `approval_status` transitions + terminal `group_admission` | WP03; Scenario A, N-S08/09/12 |
| Per-field evidence | `field_evidence` rows = receipt links | WP03; receipt link equality test |
| Interval conflicts | `exclusive_interval` + `interval_transition` identity + conservative possible-range rules (store contract §7) | WP04 (catalog), WP03 (admission check); V1-P08/P10, N16, D4-N13/N19, IV-T |
| Receipt integrity | canonical receipt + digest + recomputation; `integrity_incident` | WP03, WP05 |
| Authorized restore and promotion | restore inspection with new instance/lineage, suspended approvals; promotion/handoff/retirement | WP05; GI03, BR/LW cases |

## 4. Actual AI path (RV-04 minimum viable route)

### 4.1 Route and recipient

One route at a time, recorded as an immutable `route` revision whose `route_status` becomes `approved` only after owner decision **O-1**. All transports implement one interface (`send(request_bytes, deadline) -> outcome`), selected per route revision; validation, persistence, review and admission are identical for all of them:

| Transport | What it is | RV-04 evidence value | Role |
|---|---|---|---|
| **Integrated HTTPS adapter** (preferred) | stdlib HTTPS POST to one approved programmatic endpoint with an owner-provisioned key in the per-user protected store | Genuine and integrated | **Daily-use route.** Developed first (WP02) against in-process stub transports that return canned, malformed, oversized, late and failing responses; no network in tests. Activated only after O-1 and V-07. |
| **Manual bridge** | PRIMS writes the exact canonical context plus the versioned instruction template to a file the owner opens; the owner submits it to an authorized interactive model and pastes the model's JSON reply back; PRIMS matches by `request_id`/attempt only | **Genuine model proposal** if the owner actually uses an authorized model and the route approval covers that recipient and disclosure; labeled "temporary manual bridge, not integrated UX" (DS-10 §1; AI delivery amendment) | Genuine **synthetic validation** and **fallback** when the adapter route is unavailable; never the intended daily UX |
| `dev_fixture` | deterministic local function | **Not RV-04**, not AI | DEV stores only |

**What a missing O-1 blocks:** only provider activation (any `approved` route revision, any byte leaving the machine) and RV-04/L2 evidence. It does **not** block the validator, context builder, request/attempt/ingest persistence, the adapter and bridge code with stub tests, fixtures, review and admission, which proceed on synthetic data. No provider is selected, authorized or called by DS-12 planning.

### 4.2 Entitlement, authorization, cost and disclosure evidence (all outside the public repository)

- **Product provider vs development models.** The *product* route (what PRIMS sends at run time for the owner's research workflow) has its own entitlement, cost and disclosure approvals under O-1. The *development* models used to build PRIMS (§5.5) are a separate allocation under RESOURCE_POLICY; using a model for development never implies entitlement, cost approval or disclosure approval for the product route, and vice versa.
- **Entitlement:** a subscription to an interactive product is **not** API entitlement (A3-10; projection §2). The HTTPS route needs owner-recorded evidence that programmatic use is permitted for that account and endpoint. No credential scraping, browser automation or cookie reuse.
- **Cost:** owner-approved envelope per route (per-attempt size bounds and an attempt allowance); PRIMS enforces the request size cap and a configured output-size parameter and counts attempts locally. No paid fallback, no automatic retry, so cost is bounded by explicit user actions.
- **Disclosure:** for development and RV-04 evidence, **synthetic input only**. The route record stores purpose, recipient and `disclosure_scope` (field paths); both are digest-bound into `authority_binding_digest` and rechecked at dispatch (DS-10 §6.2). Real-data disclosure requires the separate gate-6 approval for that domain and recipient.
- References to these approvals (`entitlement_ref`, `cost_approval_ref`, `disclosure_approval_ref`) are opaque IDs of private owner records.

### 4.3 Bounded request and response

- **Request:** the DS-10 §6.2 context object (source revision text, full catalog, candidate snapshot ≤100 pairs, trusted context) plus instruction template version; canonical bytes ≤ 512 KiB [provisional; fixed at WP02 review]; no database upload, file reading or unrelated context.
- **Response:** exactly one JSON object of schema `prims.proposal/1`, ≤ 64 KiB after transport decoding; transport body cap 256 KiB [provisional]. The HTTPS decoder extracts one text payload from the provider envelope and requires it to be the JSON object itself; no repair of fences, quotes or truncation. The manual bridge accepts pasted JSON only.

### 4.4 Persistence, validation and outcomes

- **T-REQ** persists `proposal_request` (context digest + authority binding digest), `request_context` (exact bytes), `request_candidate` pairs and attempt `prepared` **before any external effect**; **T-DISPATCH** recomputes the authority preimage and context digest from current rows and stored bytes, and commits `dispatched` **before** bytes leave; any difference gives `not_sent` (store contract §8.3, DA-1; DS-10 §6.2).
- **T-INGEST:** lineage/instance check before parse (`REC_OLD_LINEAGE` held); strict parse (canonical errors); envelope validation (`RESP_*`, `REQ_*`); group validation (`GROUP_*`); outcome `proposal_committed` / `held_persisted` / `rejected` / `denied` per DS-10 §4; partial responses are never admitted.
- **Timeout:** HTTPS attempts carry a deadline (default 120 s [provisional]); on expiry the attempt becomes `timeout`. Connection loss after send, or crash after `dispatched`, gives `unknown`. Manual bridge attempts have no automatic deadline; the owner can cancel.
- **No automatic resend:** a new attempt requires a new explicit request (new `request_id`), shown with its disclosure and cost note; old attempts and late responses stay historical and inert, matched by attempt identity only (DS-10 §6.3).
- **Offline / pending fallback:** with no approved route or no network, capture completes and the Stream shows `pending_reason=offline_no_approved_route` or `no_route_authorized`; nothing is queued for automatic send on reconnect (DS-09 §4.2). Manual structured entry and correction remain available through the same validator; they are RV-01 evidence, **not** RV-04.

### 4.5 RV-04 evidence definition

RV-04 is evidenced only by: a genuine model response, through an approved route (bridge or HTTPS), to **synthetic** multi-event input, validated, grouped, reviewed and admitted with source links, plus the ambiguity, stale-base, retry/replay, timeout/unknown and offline-fallback cases of A2-04 run on the same build, recorded with build ID, route ID, attempt IDs and digests (no keys, no account identifiers in public records). Fixtures and manual entry are excluded.

## 5. Delivery plan

### 5.1 Four evidence levels (never merged)

| Level | Meaning | Evidence owner | Approval point |
|---|---|---|---|
| **L1 Internal synthetic checkpoint** | slice and package tests on a developer checkout with fixtures | package owner; WP integration owner | independent review of each critical package |
| **L2 Genuine authorized AI / RV-04** | §4.5 on synthetic input | WP02 owner + independent reviewer | owner O-1 before the first send; owner acknowledgment of evidence |
| **L3 Installed complete R1 (synthetic)** | all six gates' synthetic evidence on the installed runtime (gate 6 only its synthetic usability part) | WP06 integration owner; independent critical review | owner review of exact release candidate |
| **L4 Owner real-use approval** | gate 6: domain and AI recipient approvals, paired workflow judgement | owner | owner, separately per domain |

### 5.2 First 24–48 h vertical slice (L1, decision point)

Scope (CLI plus Tk debug screens on one store): genesis → **capture** (operation/receipt) → **scoped candidates** (alias/identifier/substring, bounded page with coverage) → **formal typed proposal** (V1 validator; HTTPS adapter against in-process stubs and the `dev_fixture` route in DEV; no network) → **review** (groups, approve with acknowledgments, edit invalidation, reject/reopen) → **transactional admission** (records, relations, field evidence, receipt, replay) → **source-linked query** (records by source, source by record). In parallel: the bounded UI spike S-UI1 if O-2 is approved (technology §5), otherwise the same checks on Tk; WP05 backup/restore-inspection on the I-2 interface drafts with a temporary destination; WP06 packaging work on a developer machine.

Exit evidence: slice tests green; DS-10 canonical vectors, fixture digests and V1-P13/N29 reproduced; spike or Tk check results; **actual active effort per package** (§5.4); open P0/P1 list. Decisions: formal UI (PySide6 or Tk), re-estimate, continue or re-plan.

### 5.3 Seven-day objective (sequencing sketch, not a forecast)

The seven-day figure is the I12 **objective**, not a forecast or a commitment; it is re-estimated from measured active effort at the 24–48 h slice (§5.4). Day numbering starts when implementation claims are authorized (O-6). The table shows intended sequencing and parallelism only.

| Day | WP01 store/service | WP02 stream/AI | WP03 review/admission | WP04 science/files | WP05 recovery | WP06 desktop/install |
|---|---|---|---|---|---|---|
| 1 | I-1 freeze; DS-10 core catalog fixture; schema v1, genesis, authority, capture, records, operation/receipt, canonical vectors | V1 validator port, context builder, transport interface, HTTPS adapter with in-process stubs | review/approval/ack pure logic on I-1 | catalog types DS-04/05/07 (definitions only), interval rules (pure) | lineage/retirement and restore-authority logic (pure), backup port draft | S-UI1 (if O-2) or Tk checks; runtime bundle draft |
| 2 | candidates/FTS, query, slice integration; I-2 file/recovery/migration interfaces | request/attempt/ingest end to end; manual bridge | admission transaction, replay, incidents | — | backup to a temporary destination | worker-thread UI skeleton in the selected toolkit |
| — | **24–48 h checkpoint: measure, re-estimate, UI decision** | | | | | |
| 3 | fixes, scale harness (V-05/06) | genuine route activation and run only if O-1 (L2) | interval checks, acknowledgments | bindings, specimen/attempt/observation chain, analysis/figure/manuscript records | independent-destination backup once O-4 is set | Stream/review/records screens |
| 4 | migration framework (staged copy) | timeout/unknown/held paths, GI03 part | receipt integrity on restore | intake (reference, group, exceptions), checkpoint (managed bytes), locate/open/relink | restore inspection, semantic verification | files and system screens |
| 5 | fault harness | RV-04 negative set | — | path/reparse/duplicate tests (V-04) | promotion/handoff, export package, upgrade test | installer, upgrade side-by-side |
| 6 | — | — | — | — | fault injection (backup/restore) | installed disconnected gate runs (L3) |
| 6–7 | independent critical reviews of WP01/03/05 and integration; repair cycle | | | | | owner gate-6 synthetic session |
| 7 | evidence assembly; release decision only if all six gates and RV-04 pass with approvals | | | | | |

### 5.4 Re-estimate from evidence

- **No effort evidence exists yet.** Commit timestamps are not evidence of effort and are not used. The one qualitative lesson retained from the exploration is that B-F02 found 29 of 33 new regression tests failing on a previously "complete" tree: **review latency, repair cycles and external prerequisites**, not typing speed, are expected to bind.
- **Measurement:** each package records actual active effort (hands-on hours of implementer and reviewer, separately), wall-clock elapsed time, repair cycles and waiting time on prerequisites, from claim to independent review verdict. At the 24–48 h slice these figures replace every planning assumption.
- **Re-estimate at the slice:** L1 remainder, L3 and the date of the first installed gate run are re-estimated from the measured per-package active effort and review turnaround; the result is recorded as a forecast with its basis. Until then the only figure is the seven-day **objective**. L2 depends on O-1; L4 depends on the owner's real-use domain approval and is not scheduled.
- **Re-estimation triggers (after the slice):** any critical package (WP01/03/05) failing independent review twice; O-1, O-2, O-4 or O-5 unresolved when the dependent step is next; S-UI1 failure; V-01 clean-install failure; DS-10 §5.6 not reviewed when WP02/03 freeze; measured scale (V-05) showing a query or backup design change; any P0.

### 5.5 Critical path and resource constraints

Critical path: owner decisions (O-6 plan acceptance and claims; O-1 route) → WP01 schema/service freeze (end of day 1) → WP03 admission → WP04 scientific/file workflow → WP05 independent backup/restore/promotion (needs O-4) → WP06 installed gate runs (needs O-5) → independent critical reviews → owner gate 6.

Constraints: one schema owner (no parallel DDL); independent reviewer availability for three critical packages; one clean non-admin Windows environment (needed for installed verification, not for WP06 development); one owner-approved independent backup destination (needed for gate-4 evidence, not for WP05 development); owner time for O-decisions and the gate-6 session.

**Development model allocation** (separate from the product route, §4.2): prefer available subscription-backed Claude capacity for implementation and review; use DeepSeek and Codex where their actual capability, cost and availability fit a bounded task (for example an independent second review, or mechanical porting with tests). No fixed quota allocation, no publication of personal quota or usage figures, no unattended dispatch and no added spending; quota state unknown means owner-approved manual use only (RESOURCE_POLICY). Reviewer independence follows WORKFLOW regardless of which model performs it.

### 5.6 Implementation, activation, installed verification and release prerequisites

These classes are separate; a later class never waits on an earlier class's unrelated items, and an earlier class never claims a later one.

| Class | Meaning | Prerequisites |
|---|---|---|
| **Implementation** (synthetic, developer checkout) | code, tests and package evidence on synthetic data | O-6 claims; I-1/I-2 interfaces; DS-10 core catalog fixture. **Not** O-1, O-4, O-5 or the clean Windows environment. |
| **Activation** | switching on something with external effect or a new dependency | provider route: O-1 + V-07; PySide6: O-2 + S-UI1; independent backup destination: O-4 |
| **Installed verification** | gate runs on the installed runtime (L3) | O-5 clean non-admin Windows environment; V-01; O-4 for gate 4 |
| **Release / real use** | owner release decision and real-use approval (L4) | all six gates; RV-04 with L2 evidence; O-9 per domain and recipient; P0/P1 = 0 for affected scope |

## 6. A3 workload and performance measurements (baseline, no invented thresholds)

Measured on synthetic data on the installed runtime where noted; results recorded with build ID, hardware class (sanitized) and method; owner sets targets after the baseline (A3-03).

| ID | Measurement | Package |
|---|---|---|
| M-01 | Candidate lookup and Stream/query page latency, warm and cold, at 10k / 100k / 500k records and relations | WP01 |
| M-02 | CJK and technical-token search recall on a seeded synthetic corpus; FTS index size; sub-3-character fallback cost | WP01 |
| M-03 | DB, WAL and temp growth per 1k admissions; checkpoint behaviour | WP01 |
| M-04 | Admission transaction time for representative groups (1–32 operations) | WP03 |
| M-05 | 500-member group listing/registration (U03) incl. offline/placeholder members; hashing throughput and cancel latency | WP04 |
| M-06 | Backup and restore-verification time and bytes at M-01 scales plus managed bytes | WP05 |
| M-07 | UI responsiveness during backup/hash (input-to-paint), CPU/memory/IO of the whole app, under a concurrent CPU/IO load standing in for native tools | WP06 |
| M-08 | Install size, first-launch time, upgrade time | WP06 |
| M-09 | Active vs wall time, corrections, wrong links, deferred work for representative journeys vs current tools (A2-03 template) | WP06 + owner |

## 7. Fault-injection priorities

Representative faults under the existing gates (A4 routes; DS11 LW/BR and DS03 RI/PV desk cases; projection GI03). Priority 1 must pass before L3; priority 2 before L3 unless the owner defers with reason.

| Pri | Fault | Expected | Gate | Package |
|---|---|---|---|---|
| 1 | Kill at each admission stage (after objects, after relations, before receipt) | full rollback; replay returns nothing or the one receipt; no partial records | 3/4 | WP03 |
| 1 | Crash after `dispatched` | attempt `unknown`; no resend; new request explicit | 3 | WP02 |
| 1 | Late response after restore / replacement (GI03), including unchanged SourceID/revision | held inert; no admission; approvals suspended | 3/4 | WP02/WP05 |
| 1 | Receipt-write failure / disk full during admission or capture | `CAP_NOT_DURABLE` / rollback; no false "saved" | 3/4 | WP01/WP03 |
| 1 | Second process opens the same store | refused write; actionable message | 3 | WP01 |
| 1 | Backup interrupted (transfer, marker), destination removed, disk full | incomplete generation, previous known-good intact | 4 | WP05 |
| 1 | Restore without current authority; restored grants revoked | denied / held; no resurrection | 3/4 | WP05 |
| 1 | Path traversal, junction/reparse, case/Unicode alias, reserved names in intake and restore | refused or held; nothing outside envelope opened | 3 | WP04/WP05 |
| 2 | Crash between managed-byte finalize and link transaction | reconciled from intent; no deletion of ambiguous files | 3/4 | WP04 |
| 2 | Migration interrupted; newer-schema store opened by older build | original intact; write refused | 5 | WP01/WP05 |
| 2 | Rollback requested after new work on the migrated lineage | rollback refused; both stores preserved; reconciliation plan required (LN-T) | 5 | WP05 |
| 2 | Source file changes during hash/copy | rejected or recorded as unstable; never asserted as the original version | 3 | WP04 |
| 2 | Clock rollback / unknown offset during grants and captures | held where freshness is uncertain; capture keeps the literal | 3 | WP01 |

Power-loss durability on consumer hardware is documented as unverified unless the owner provides a test environment.

## 8. Release gates → tests, evidence owners and approval points

Exact gate text: PROJECT_SCOPE "R1 release gates". This mapping refines routes (projection §5; DS02_ACCEPTANCE_BASELINE §4); it adds no gate and weakens none.

| Gate | Exact tests (representative; IDs from pinned contracts) | Evidence owner | Approval point |
|---|---|---|---|
| **1** Integrated synthetic workflow, multi-view retrieval without extra copy; I12 actual AI proposal, grouped review, source-linked admission, ambiguous/stale/retry | DS-04 Example A chain and D4-P01..P20 (N01..N21 negative); DS-05 Examples A/A2/C and D5-P/N; DS-07 Example A, D7-P/N; DS-10 V1-P01..P12, N01..N28, Scenarios A/B; DS-09 N-S01..N-S23; U03 500-member group; query of the same asset from specimen, attempt, dataset and figure views with byte-count unchanged; **L2 RV-04 run** (§4.5) | WP04 (science/files), WP02/WP03 (AI path) | independent review; owner acknowledgment of RV-04 evidence |
| **2** Original names/paths kept; external unavailable shown; local new/edit/search/paper organization offline; actual disconnected test on installed runtime | installed runtime with network disabled: capture, manual create/revise, search, manuscript/figure records, intake reference with source offline (`offline`/`placeholder` axes), pending AI state; V-01 install cases | WP06 | independent review of the run record |
| **3** Domain isolation, traversal denial, missing files, exact duplicate detection without delete, no unapproved export/upload | generic denial (12-path B-F02 set, V1-N07/N08/N21, N-S06/N-S15), cross-domain probes incl. counts; traversal/reparse/alias (V-04); missing and duplicate bytes (RI03, FI03) with no deletion path; provider egress only via approved route with disclosure recheck; DEV/real store separation (D-02, V35) | WP01 (authority), WP04 (paths/files), WP02 (egress) | independent critical review (security/permissions) |
| **4** Consistent backup of metadata + managed attachments incl. relations and location manifests; restore into clean separate directory; compare records, relations, hashes; distinguish uncached external refs | backup to the owner-approved independent destination (O-4); restore inspection; semantic fingerprint, receipt/approval/context digests, field-evidence ↔ receipt equality, managed-byte digests; external refs listed as not backed up; fault set §7 rows 6–7; promotion/handoff exercise | WP05 | independent critical review; owner witnesses one restore exercise |
| **5** Open export and permitted files; recover without institution/AI; IDs/relations survive; upgrade on fixture with rollback/recovery path | versioned JSON/JSONL export + inert HTML/CSV view, reimport-free verification of IDs/relations/definitions; restore with network and AI disabled; schema migration v1→v2 on fixture via staged copy after retiring the writer at a verified cutoff; rollback only through a new successor lineage when no newer work exists, otherwise preserved with a reconciliation plan; refusal of newer schema; standalone export reader EX-1 | WP05 (export/migration), WP01 (migration framework) | independent critical review |
| **6** Real-use approval of domain and AI recipient/use before actual data; user validates capture incl. AI review/correction burden, retrieval, offline fallback; P0/P1 block | owner synthetic paired comparison (M-09, A2-03 evidence rows); then separate owner approvals per real domain and recipient; open P0/P1 = 0 for affected scope | WP06 + owner | **owner** (L4) |

Optional/future tests (network nodes, GC, RV-05/06 recall, adapters) run only when activated (projection §5).

## 9. R1 versus later boundaries

| In R1 | Later (requirement retained, reason, review node) |
|---|---|
| RV-01 capture/manual fallback; RV-02 group references; RV-03 retrieval/open/relink; RV-04 narrow assisted path | **RV-05** NL recall (R1+; needs a retrieval design and disclosure review; review after L4); **RV-06** literature/Zotero (R1+/R2, DS-08; after RV-05 or by owner priority) |
| Generic DS-04/05/07 minimum records, bindings, analysis/figure/manuscript/evidence links | **Full DS-06** compute adapters (R2; RV-08/09) and **full DS-08** (R2; RV-12) — not R1 prerequisites (DS02_ACCEPTANCE_BASELINE §5) |
| Single primary writer, manual handoff/disaster replacement | **Multi-writer sync**, enrolled nodes, scheduled backup (R1+/R2+; DS11 RNC; separately evaluated) |
| One explicit model round trip per user action | **Agentic automation**, unattended admission, multi-provider routing (deferred; ADR-0010; no date) |
| Windows desktop: PySide6 Qt Widgets if O-2 and S-UI1 pass, otherwise Tk/ttk; Tk debug/validation screens in any case | mobile capture (ADR-0009 "to be evaluated"), macOS/Linux |
| No delete path; restrict + reviewed purge procedure | purge tooling and retention automation (DS-11 §7; when a domain requires it) |
| Encryption: none claimed | at-rest encryption/key custody if a domain's protection envelope requires it before admission (AD §6) |

The RESEARCH_WORKFLOW_ACCEPTANCE §8 ledger rows RV-01..RV-13 stay as they are; WP packages will link their evidence when claims exist.

## 10. Governance clarifications

- **V1-P11** is recorded as *calibration-slot validity*: a binding may validly have zero calibration edges, and that absence asserts nothing about calibration validity, necessity or use. It is **not** an unconditional admission of the ambiguous cf01 group; cf01's printed `11:30` boundary remains `GROUP_ACTUAL_USE_OVERLAP_UNKNOWN`, admissible only through explicit review acknowledgment (store contract §§7, 9, 16; `development/R1_DESIGN_ACCEPTANCE.md`).
- **E-R01 provenance (corrected in DS-12-P02):** E-R01 was a separate independent bounded review of the E package (committed-source evidence helper). Its reported evidence and the later I-R01 tests at integration are distinct evidence items and must remain distinguishable; neither substitutes for the other, and neither is an author report. The historical acceptance record (`development/R1_DESIGN_ACCEPTANCE.md` at `9acb4c3`) is preserved unchanged; this plan does not amend or reinterpret its wording. This plan uses the helper's output only as a locator and independently recomputed every fingerprint it relies on (§1.1, 32/32 match).
- **Exploration evidence status:** the DS-12-A01 EVIDENCE file is an implementer record. I-R01 independently re-ran its 156 tests at integration (historical evidence, PASS WITH SPECIFIC CONDITIONS); the acceptance record states that DS-12 is not accepted on the basis of the exploration prototype. The same author wrote the exploration and this plan; the plan therefore requires independent bounded review before use.

## 11. Blockers and residual risks

No blocker prevents **review** of this plan. The following hold the named later steps:

| ID | Blocks | Condition |
|---|---|---|
| B-1 | Any product implementation | owner acceptance of this plan/ADR-0007 and authorized claims (O-6) |
| B-2 | L2 / RV-04 / assisted R1 | O-1 route decision with entitlement, cost and disclosure approvals |
| B-3 | Gate 4 evidence | O-4 independent backup destination |
| B-4 | Gate 2 and L3 | O-5 clean non-admin Windows environment |
| B-5 | WP02/WP03 interface freeze for multi-revision pins | DS-10 owner review of the proposed §5.6 amendment (O-7); until then such groups are held |
| B-7 | WP04 interface freeze for places, custody and optical-path bindings | owner confirmations PIN-02..04 (O-11) |
| B-8 | Formal PySide6 UI and extensive WP06 screen work | O-2 and S-UI1 evidence (otherwise Tk) |
| B-6 | L4 | owner real-use domain and recipient approvals |

Residual risks: PySide6 dependency weight and LGPL compliance, or the Tk UX ceiling if the fallback is used; unverified power-loss durability; asserted actor identity within one OS account (restore authority record limited accordingly); no lawful-purge automation; FTS recall unmeasured; bridge friction when used as fallback; schedule dominated by review and owner availability; no effort data until the slice.

## 12. Owner decisions requested

| ID | Decision | Recommended |
|---|---|---|
| O-1 | Product AI route: provider, endpoint, entitlement, cost envelope and synthetic disclosure scope for the integrated HTTPS adapter; whether the manual bridge may be used for synthetic validation/fallback | Approve one HTTPS route for synthetic RV-04 when entitlement is confirmed; allow the bridge for synthetic validation and fallback. Separate from development-model use. |
| O-2 | Dependency policy for R1 | smallest appropriate set; approve obtaining exact PySide6 wheels for spike S-UI1, and activation if S-UI1 passes; core stays stdlib-only |
| O-3 | Repository licence | owner choice; not needed for personal R1 use |
| O-4 | Independent backup destination for synthetic gate-4 tests (and later real use) | name one removable or second-device target |
| O-5 | Clean non-admin Windows environment for install tests | provide one account or machine |
| O-6 | Accept ADR-0007 candidate and this plan; authorize WP01–WP06 synthetic implementation claims | after independent bounded review |
| O-7 | PIN-01 closure | review the proposed DS-10 §5.6 amendment (commit `9779309`; V1-P13, V1-N29); accepted fixtures unchanged |
| O-8 | Gate-6 representative tasks and baseline (A2-03) | U01–U06 subset chosen before day 6 |
| O-9 | Real-use domain and AI recipient approvals | later, per domain |
| O-10 | How restore authority is re-established when both the live primary and the recovery authority record are lost | explicit setup-class policy act by the owner, recorded as its own operation (store contract §14.1); never via restore |
| O-11 | PIN-02..04 owner confirmations (ActorRef/IdentifierClaim physical form; places and custody; optional binding → structure-group edge) | confirm store contract §§6.3, 10.1 before the WP04 interface freeze |

## 13. Validation of this plan

Commands run on the planning branch (results in the task report): `context.py validate`, `context.py check DS-12`, `context.py check DS-12 --phase final_r1_plan`, governance unittest discovery, fingerprint recomputation, staged-diff publication review. No product tests are claimed by this plan.

### 13.1 DS-12-P02 bounded probes (executed)

Bundled SQLite 3.54 via the uv-managed CPython 3.12, `:memory:` databases, `PRAGMA foreign_keys=ON`, synthetic rows only. Each probe builds only the minimal DDL for one mechanism of the store contract; **this is not an execution of the physical schema, which remains untested as a whole.** The probe script is not committed (planning evidence only).

| Probe | Correction | Mechanism | Result |
|---|---|---|---|
| DP-1 | SC-C03 | domain + current policy commit together; missing, nonexistent or other-domain current policy rejected at COMMIT (deferred composite FK) | PASS |
| PT-1 | SC-C03 | record pointer deferred FK; successor-only pointer trigger; immutable revisions; revision-chain CHECK | PASS |
| DC-1 | SC-C03 | composite `(domain_id, …)` FKs reject cross-domain relation endpoint and evidence source; historical pin of rev 1 while current is 2 accepted without CAS | PASS |
| CM-1 | SC-C03 | record revision type version must be a member of its validating catalog; reusable definitions; one version per key per catalog | PASS |
| FE-3 | SC-C02 | exactly-one polymorphic evidence target; exact DS-10 wire enums; basis-specific fields; manual-entry mapping (basis NULL); duplicate path rejected (11/11 negatives) | PASS |
| OR-1 | SC-C01 | no reverse receipt column; receipt insert completes the operation; direct completion rejected; no receipt for `unknown` or `failed_no_effect`; terminal states not reopened; one receipt per operation; DS-09 vs DS-10 scope uniqueness | PASS |
| WD-1 | SC-C05 | retirement only via `quiescing` with a cutoff record; retired lineage cannot be reactivated (5/5 attempts rejected) | PASS |
| LN-1 | SC-C05 | rollback creates a successor lineage only without newer work after migration activation; otherwise preserve and reconcile (decision function) | PASS |
| AK-1 | SC-C02 | acknowledgments immutable and insertable only in the approval creation transaction | PASS |
| IV-1 | SC-C04 | transition-identity classification, both orders, 12 cases incl. cf01 → overlap-unknown (also with explicit offsets), V1-P10 → disjoint, distinct anchors → unknown, inconsistent shared transition → GROUP_SEMANTIC, mixed frames, null bounds (decision function) | PASS |
| RA-1 | SC-C06 | restore authority only from the live active primary or the independent recovery record; restored grants and dialog confirmation never authorize; whole-manifest scope (decision function) | PASS |

11/11 PASS. IV-1, LN-1 and RA-1 test the specified decision rules in Python, not product code.

## 14. Recommendation

**READY FOR FINAL BOUNDED DELTA CONFIRMATION**, with B-1..B-8 holding implementation, activation, installed verification and real use as listed. DS-10 §5.6 remains a proposed amendment until reviewed (O-7).

## 15. DS-12-P02 condition dispositions

The DS-12-R01 review text with its PR-01..PR-10 numbering is not present in any repository branch available to this task, so dispositions are keyed to the DS-12-P02 brief's condition sections; mapping to PR numbers is left to the confirming reviewer.

| Condition (P02 brief) | Disposition | Where |
|---|---|---|
| PIN-01 `base` revision-set encoding | Closed by proposed amendment: integer for one revision, strictly ascending list of ≥2 for several, locally derived, invalid forms rejected without repair; historical pins separate from CAS; one row per pair. Positive V1-P13 (two revisions of `cfg_syn_pump_700`) and negative V1-N29; accepted 11 fixture digests and 4 canonical vectors unchanged | DS-10 §§3.5, 5.2, 5.6, 10 (`9779309`); store contract §9 |
| SC-C01 operation/receipt | Closed: no reverse receipt column; one receipt per completed operation; durable intermediate states and terminal outcomes; authority recheck on replay; typed conflict/in-progress/unknown results; no receipt for unfinished effects | store contract §8.1; OR-1 |
| SC-C02 wire mappings and evidence | Closed: exact wire enums; `admission` kept in the operation preimage; manual evidence mapping; receipt linkage from rows; polymorphic target integrity; restore recomputation; immutable acks bound to the exact approval and verified before admission and on restore; no wire fixture changed | store contract §§6, 9.1; FE-3, AK-1 |
| SC-C03 relational integrity | Closed: domain/current-policy composite deferred FK; domain-consistent composite keys; catalog membership separate from definitions; `validated_catalog_version`; deferrable creation order and pointer integrity; no CAS on evidence pins | store contract §§4, 5; DP-1, PT-1, DC-1, CM-1 |
| SC-C04 transition-specific interval evidence | Closed: `interval_transition` identity replaces independent flags; start/end evidence required; cf01 overlap-unknown; null bounds, precision, unknown offsets and mixed frames conservative | store contract §7; IV-1 |
| SC-C05 migration and writer designation | Closed: retire at verified cutoff before activation; terminal retired state; rollback only through a successor lineage without newer work, otherwise preserve and reconcile; inspection → recovery candidate transition | store contract §§3, 13; WD-1, LN-1 |
| SC-C06 independent restore authority | Closed: authority from the live primary or the recovery authority record outside store and backups; target/store/domain/operation scope; durable receipt; restored grants and dialogs never authorize; trust-model limits stated; O-10 for lost authority | store contract §14; RA-1 |
| PIN-02/03 dispositions | Adopted pending owner confirmation (O-11): ActorRef slots with typed unknown; IdentifierClaim rows only; places separate from file locations; custody via state records with single authority; optical path as `structure_group`, binding keeps instrument identity; PIN-04 open | store contract §§6.3, 10.1, 19 |
| Named test obligations | Recorded as obligations (not functionality): PT-T, EV-T, DA-1, RT-1, CK-1, CO-1, CS-1, EX-1, AK-T, IV-T, SR-T, LN-T | store contract §18; packages |
| Technology | PySide6 Qt Widgets formal R1 UI conditional on O-2 + S-UI1; Tk/ttk debug, validation, fallback; smallest appropriate dependency set; nothing downloaded or installed | technology §§1, 4–6 |
| Product AI route | HTTPS adapter preferred and developed first with in-process stubs; bridge for synthetic validation and fallback; one interface; product entitlement/cost/disclosure separate from development models; missing O-1 blocks only activation and RV-04 | §4 |
| Parallel execution and resources | I-1 minimal; file/recovery/migration interfaces in I-2; early DS-10 core catalog fixture; WP01 sole schema owner; early pure modules, WP05 and WP06 work; prerequisite classes separated; commit-timestamp effort evidence removed; objective vs forecast; development model preference without quotas | §§5.2–5.6; packages |
| Governance and evidence | E-R01 corrected; historical acceptance record preserved; six gates and V1-P11 retained; accepted vs proposed locators distinguished; bounded probes run | §§1, 10, 13 |
