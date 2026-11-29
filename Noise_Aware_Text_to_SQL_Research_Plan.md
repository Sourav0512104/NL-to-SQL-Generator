# NOISE-AWARE TEXT-TO-SQL GENERATION WITH SMALL LANGUAGE MODELS

*A research project: problem formulation, methodology, experimental design and evaluation*

Code-free, detailed project explanation

# 1. Executive Summary

Natural Language-to-SQL (NL-to-SQL) systems convert questions written in ordinary language into SQL queries that retrieve information from relational databases. They can make data more accessible to people who do not know SQL. However, a model that performs well with a clean database schema may become unreliable when the schema information supplied to it is incomplete, noisy, ambiguous, outdated, or mixed with irrelevant information.

This project investigates that problem for small language models (SLMs). In a realistic system, a schema-retrieval component selects potentially relevant tables, columns, relationships and descriptions before the model generates SQL. Retrieval can return irrelevant tables, omit required columns, include similarly named fields, or provide misleading descriptions and example values. The model must identify relevant evidence and avoid inventing unsupported database elements.

The proposed research combines four elements: a controlled benchmark of schema retrieval noise; baseline evaluation of small language models; parameter-efficient supervised fine-tuning and preference alignment; and deterministic SQL verification. The aim is to improve robustness while preserving clean-context accuracy and avoiding excessive refusal to answer. The project evaluates not only whether SQL executes, but whether it is grounded in the actual schema and correctly answers the question.

# 2. Background and Motivation

## 2.1 NL-to-SQL generation

A natural-language question rarely maps directly to a single database column. A question such as “Which five products had the highest sales last month?” may require identifying product and sales tables, finding the correct join path, choosing a date field and monetary measure, aggregating values, sorting results, and applying a limit. A query can be syntactically valid yet answer the wrong question because it uses an incorrect date column, joins unrelated tables, confuses quantity with revenue, or filters on a nonexistent value.

## 2.2 The schema retrieval challenge

Large databases may contain hundreds or thousands of tables and columns. Supplying the entire schema to a language model can consume its context window, increase cost, and distract it with unrelated information. Retrieval systems reduce this burden by selecting a smaller subset of schema elements based on the user's question. This makes the task more efficient but introduces a new source of uncertainty: the retrieved context may not contain exactly the information needed.

Schema noise is broader than irrelevant text. It includes omission of required elements, misleading near matches, inaccurate descriptions, stale metadata, duplicate entries, incorrect relationship information, and value hints taken from the wrong column. These conditions occur in practice when databases evolve, documentation is inconsistent, retrieval is approximate, or schema names are cryptic.

## 2.3 Why small language models?

Small language models are attractive for local deployment, lower inference cost, privacy-sensitive environments, reduced latency, and limited hardware. They can be adapted with parameter-efficient methods. However, their capacity to resolve ambiguity and ignore misleading context may be limited. Studying them makes it possible to investigate how far careful data design, alignment and verification can improve reliability under realistic resource constraints.

# 3. Problem Statement and Research Questions

Given a natural-language question and a retrieved representation of a relational database schema, a small language model must generate SQL that correctly answers the question. The retrieved schema may contain irrelevant, misleading, incomplete, duplicated or incorrectly ranked information. Standard evaluation on clean schema context does not adequately measure model reliability under these conditions.

The research problem is to develop and evaluate a training-and-verification approach that improves small-model robustness to schema retrieval noise, reduces unsupported table, column and value references, preserves performance on clean and answerable examples, and supports abstention when the available evidence is insufficient.

## Research questions

- How much does NL-to-SQL performance decline as retrieved schema context becomes noisier or less complete?

- Which noise types cause the greatest degradation: irrelevant elements, near matches, omissions, misleading descriptions, stale metadata or value distractors?

- Can parameter-efficient supervised fine-tuning improve the model's ability to ground generated SQL in relevant schema evidence?

- Does preference-based alignment further favour grounded, correct and appropriately cautious responses?

- How much additional reliability can deterministic SQL and database verification provide, and what errors remain beyond its reach?

- Can robustness be improved without harming clean-context accuracy or causing excessive abstention?

# 4. Aim, Objectives and Scope

## Overall aim

To benchmark and improve the robustness of small language models for natural-language-to-SQL generation when retrieved database schema context is noisy, incomplete or misleading.

## Objectives

- Construct a reproducible benchmark containing clean schema contexts and controlled noisy variants.

- Define noise categories and severity levels so that performance changes can be attributed to specific retrieval conditions.

- Measure baseline performance of small language models under clean, noisy and oracle schema contexts.

- Apply parameter-efficient supervised fine-tuning to teach schema-grounded query generation and appropriate uncertainty handling.

- Create preference comparisons that reward grounded, valid outputs over hallucinated or unsupported SQL.

- Design deterministic checks for SQL structure, identifiers, query safety, execution and selected value-grounding conditions.

- Evaluate accuracy, robustness retention, hallucination, abstention quality, latency and resource use.

- Use ablation studies to estimate the contribution of each component.

## Scope and assumptions

The initial study should focus on relational databases and one explicitly stated SQL dialect, such as SQLite-compatible SQL. The supported query scope should be defined in advance—for example, selection, filtering, joins, grouping, aggregation, ordering, subqueries and limits. Vendor-specific functions, stored procedures, recursive queries and advanced constructs can be excluded or evaluated separately. All experiments should use benchmark databases or disposable read-only copies rather than production systems.

# 5. Proposed System Architecture

The system is organized as a sequence of stages, each with a distinct responsibility. Separating the stages makes it possible to determine whether a failure originated in retrieval, model generation, or verification.

| **Stage**                  | **Purpose**                                                                                       | **Output**                                            |
|----------------------------|---------------------------------------------------------------------------------------------------|-------------------------------------------------------|
| Schema preparation         | Normalize table names, columns, data types, keys, relationships and available descriptions.       | Canonical database schema                             |
| Schema retrieval           | Select potentially relevant schema elements for a question under a context budget.                | Retrieved schema context                              |
| Noise construction         | Create controlled variations of context for benchmark experiments.                                | Clean or noisy context with known perturbation labels |
| Model generation           | Generate a SQL candidate or an explicit abstention when evidence is insufficient.                 | Candidate response                                    |
| Deterministic verification | Check parsing, identifiers, allowed statement types, database execution and selected value hints. | Pass, reject or flag with reasons                     |
| Evaluation                 | Compare predictions with reference queries and database results; measure robustness and cost.     | Metrics, plots and error analysis                     |

The noise-construction stage is primarily an experimental mechanism. In a deployed system, the context would come from the actual schema retriever. The true database schema must remain available to the evaluation and verifier, but must not be exposed to the model when the experiment is specifically testing missing-schema evidence.

# 6. Detailed Methodology

## 6.1 Research design

The study uses controlled paired experiments. Each question is evaluated against the same underlying database in multiple context conditions: clean context, one or more noisy contexts, and an oracle context containing the relevant schema evidence. The question, database and reference answer remain fixed while the retrieved context changes. This design makes it easier to attribute performance changes to schema conditions.

The main system variants are: an unmodified baseline model; the model after supervised fine-tuning; the model after preference alignment; and the complete model with deterministic verification. The same test examples, prompt contract, SQL dialect, decoding settings and evaluation procedures should be used across variants. Model identifiers, revisions, random seeds and software versions must be recorded.

## 6.2 Dataset selection and preparation

Select an established NL-to-SQL dataset that provides natural-language questions, reference SQL and access to the corresponding relational databases. Dataset selection should consider licensing, database availability, SQL dialect, diversity of questions and whether execution can be reproduced. A small manually reviewed supplementary set may be added for targeted edge cases, but its results should be reported separately from the established benchmark.

Each example should conceptually include the question, database identifier, canonical schema, reference SQL, expected execution result or reference execution procedure, relevant schema elements, and metadata about context perturbations. Reference SQL should be validated against the database before inclusion. Ambiguous or invalid examples should be corrected, excluded, or explicitly labelled.

Avoid leakage between splits. Noisy variants derived from the same original question must remain in the same split. Preferably, reserve entire databases for final testing so that the model is evaluated on schemas it did not encounter during training. A separate within-database result may be reported to measure adaptation when the database family is known.

## 6.3 Canonical schema representation

Before generating noise, represent each database consistently. For every table, store its name and available description. For each column, store its name, data type, nullability if available, and primary-key or foreign-key role. Store foreign-key relationships explicitly. Treat documentation, comments and example values as distinct evidence fields so that their source and reliability remain clear.

The true schema and the retrieved schema must be stored separately. For example, when a required column is omitted from the retrieved context, it must still exist in the underlying database and in the evaluation's ground truth. This separation is essential to distinguish an information-retrieval failure from an actual database-schema change.

## 6.4 Retrieval and context construction

Begin with a transparent retrieval baseline. Candidate tables and columns can be ranked using lexical similarity between question terms and schema names, supplemented by descriptions and relationship information. Select a bounded set of schema elements and include relevant key relationships. The context budget should be fixed or recorded so that comparisons are fair.

Measure retrieval quality independently from generation. Record whether the retrieved context contains the gold-relevant tables, columns and join relationships. An oracle-retrieval condition should also be created by supplying the relevant schema evidence directly. If a model fails with oracle context, the cause is more likely to lie in generation or reasoning than in retrieval. If it succeeds with oracle context but fails with retrieved context, retrieval quality is implicated.

## 6.5 Taxonomy and severity of schema noise

Each perturbation should be reproducible, labelled and applied without changing the underlying database or reference answer. The benchmark should include several distinct forms of noise rather than treating noise as merely additional text.

| **Noise type**                 | **How it is introduced**                                                         | **What it tests**                                                    |
|--------------------------------|----------------------------------------------------------------------------------|----------------------------------------------------------------------|
| Irrelevant schema injection    | Add unrelated tables or columns to the retrieved context.                        | Resistance to distraction.                                           |
| Near-match distractors         | Add similarly named fields, such as created_at alongside order_date.             | Fine-grained schema disambiguation.                                  |
| Required-element omission      | Remove a required table, column or join relationship from the retrieved context. | Missing-evidence recognition and abstention.                         |
| Misleading descriptions        | Attach inaccurate or ambiguous descriptions to real fields.                      | Ability to prioritize structural evidence and detect contradictions. |
| Stale or inconsistent metadata | Include outdated names or conflicting schema notes.                              | Handling of inconsistent documentation.                              |
| Value-level distractors        | Provide plausible example values sourced from a different or irrelevant column.  | Value grounding and literal selection.                               |
| Duplication and ordering noise | Repeat schema entries or place distractors before relevant evidence.             | Sensitivity to context layout and redundancy.                        |

Define low, medium and high severity before running the experiments. Severity may depend on the number or proportion of distractors, the number of omitted required elements, similarity of misleading names, or the extent of contradictory metadata. Report results by category and severity, not only as one combined score. Omission and contradiction should remain distinct from irrelevant additions because they create different reasoning demands.

## 6.6 Train, validation and test construction

Training may include clean examples and controlled noisy variants. Validation data is used to select training settings and checkpoints. The test set must remain untouched until final evaluation. All variants of one original question should remain within a single split to prevent near-duplicate leakage. A strong test design includes clean context, noisy context, oracle context and a held-out-database setting.

Training noise should not be identical in every detail to test noise. The test set should include unseen combinations or carefully held-out perturbation patterns to test whether the model learns general principles of grounding rather than memorizing a small list of noise templates.

## 6.7 Baseline model and prompt design

Choose an instruction-tuned small language model that fits the available hardware and supports the intended fine-tuning method. Record the exact model revision, parameter count, context length, quantization, license and inference configuration. If resources permit, include a second model to check whether conclusions depend on one architecture.

Use one stable prompt contract across baseline and adapted systems. It should identify the user's question, the supplied schema context, the SQL dialect and the required output format. It should explicitly prohibit inventing tables and columns and specify how to report insufficient evidence. Keep any explanation separate from the SQL field. Avoid changing the prompt only for the fine-tuned model, as that would confound the comparison.

## 6.8 Supervised fine-tuning with QLoRA

Supervised fine-tuning teaches the model to produce desired responses from examples. Each training item contains a natural-language question, a schema context and a target response. When the supplied evidence is sufficient, the target should be a correct, schema-grounded SQL query. When essential evidence is absent or contradictory, the target should be a clear abstention rather than a fabricated query.

The training set should include both clean and noisy contexts. Clean examples preserve ordinary NL-to-SQL capability. Noisy examples teach the model to distinguish relevant schema elements from distractors, recognize missing join paths, avoid unsupported identifiers and express uncertainty. Include realistic hard cases rather than only obvious malformed inputs.

QLoRA is a parameter-efficient adaptation approach. The base model is loaded in a low-memory quantized form, while a comparatively small set of trainable low-rank adapter parameters is optimized. This reduces the memory requirement compared with updating all model weights. The research report should document quantization precision, adapter configuration, trainable modules, learning rate, effective batch size, sequence length, epochs and checkpoint-selection criteria.

The fine-tuning objective is to reproduce high-quality target responses. Training examples must be checked for SQL correctness and consistent formatting. Synthetic examples should be reviewed for plausibility and should not leak hidden test answers. SFT is expected to improve formatting, schema linking and learned abstention patterns, but it does not guarantee generalization to unseen noise. This motivates the subsequent preference-alignment stage.

## 6.9 Contrastive preference alignment with DPO

Supervised fine-tuning demonstrates what a good response looks like. Preference alignment teaches the model which of two candidate responses is better for the same prompt. Direct Preference Optimization (DPO) is a method that uses preferred and dispreferred response pairs to update a model without requiring a separately trained reward model.

Each preference example contains a question and schema context, a preferred response and a dispreferred response. The preferred response should be better according to explicit criteria: semantic correctness, schema grounding, valid SQL, appropriate handling of uncertainty and compliance with the output format. The dispreferred response should represent a realistic failure, not merely an obviously broken string.

Useful hard-negative comparisons include a query using the correct order_date field versus a query using a similar but incorrect created_at field; a query joining through an evidenced foreign key versus one inventing a join; and an appropriate abstention when a required column is missing versus a confident query that fabricates it. For answerable questions, the preferred response must be the correct query rather than an unnecessary refusal.

Start DPO from the SFT checkpoint. Document how pairs were created, how many were manually reviewed, what constitutes a preference, and how contradictory pairs were handled. Compare SFT alone with SFT plus DPO on the same held-out test conditions. This determines whether preference alignment adds measurable value beyond supervised training.

## 6.10 Deterministic SQL verification

Language models generate probabilistic outputs. A deterministic verifier can enforce checks that are mechanically testable for the selected SQL dialect and database. It cannot prove that a query captures every nuance of the user's intent. Its purpose is to detect known classes of failure and prevent unsafe or structurally unsupported SQL from being treated as verified.

- SQL parsing: parse the candidate using a dialect-aware SQL parser and reject malformed statements or constructs outside the declared evaluation scope.

- Statement and safety checks: allow only read-only query operations in the benchmark; reject data modification, schema modification and multiple-statement payloads. Use read-only credentials or disposable database copies, execution timeouts and resource limits.

- Identifier validation: resolve all table and column references against the true database schema. Detect unknown identifiers and ambiguous unqualified columns.

- Relationship checks: inspect joins and compare them with known primary-key and foreign-key relationships. Flag suspicious joins, while recognizing that some valid databases use relationships not formally declared as constraints.

- Literal and value checks: when a query appears to use a database value, compare it with values from the relevant column or a controlled value index. Similarity matching may identify likely spelling or formatting mismatches, but must not silently rewrite the user's intended value.

- Execution checks: execute safely against a read-only or disposable database. Record errors, timeouts, empty results and unusually large outputs as separate observations.

- Query-plan inspection: where supported, inspect the database execution plan for expensive or suspicious operations. Treat this as a performance diagnostic, not proof of semantic correctness.

Keep the verifier's outcomes separate: syntactic validity, identifier validity, safety compliance, execution success and semantic correctness are not interchangeable. A query may parse, use valid columns and execute successfully while still answering the wrong question. Conversely, a valid query may use a legitimate join path that is not declared as a foreign key. Uncertain cases should be flagged for review rather than silently rewritten.

Fuzzy matching is a diagnostic aid. A near match can be suggested to a user or recorded as a warning, but automatically replacing a literal can change the meaning of the request. Any correction policy must be explicit, auditable and evaluated separately.

## 6.11 Abstention and selective prediction

A robust system should not attempt to answer every question regardless of evidence. If a required column or relationship is absent from the retrieved context, abstention may be safer than hallucination. However, a model that refuses most difficult questions is not useful. The benchmark must therefore label whether each context contains enough information to answer.

Measure abstention precision, recall and F1. Also report coverage—the proportion of examples for which the model attempts a query—and selective accuracy—the accuracy among attempted queries. Separate appropriate abstention on genuinely under-specified contexts from unnecessary abstention on answerable ones. This prevents a model from appearing robust simply because it avoids answering.

# 7. Evaluation Framework

## 7.1 Core metrics

| **Metric**                          | **Definition and purpose**                                                           | **Important caveat**                                               |
|-------------------------------------|--------------------------------------------------------------------------------------|--------------------------------------------------------------------|
| Exact Match (EM)                    | Agreement between normalized generated SQL and reference SQL.                        | Equivalent SQL may have different text or structure.               |
| Execution Accuracy (EX)             | Whether generated SQL returns the same result as reference SQL on the test database. | Different wrong queries can coincidentally return the same result. |
| Valid SQL rate                      | Proportion of outputs that parse and meet the supported SQL constraints.             | Valid syntax does not imply correct meaning.                       |
| Schema hallucination rate           | Frequency of references to nonexistent tables or columns.                            | Should be calculated against the actual schema.                    |
| Value-grounding error rate          | Frequency of unsupported or mismatched checked literals.                             | Not every literal must be a database cell value.                   |
| Robustness retention                | Noisy-context performance relative to clean-context performance.                     | Report raw scores and absolute drops as well.                      |
| Abstention precision, recall and F1 | Quality of the decision to abstain when context is insufficient.                     | Must be interpreted with coverage.                                 |
| Coverage and selective accuracy     | Fraction answered and accuracy among answered cases.                                 | Shows the usefulness-versus-caution trade-off.                     |
| Latency and resource use            | Generation and verification time, memory and compute consumption.                    | Important for small-model deployment practicality.                 |

## 7.2 Robustness retention

For each noise category and severity, compare performance with the clean-context result. A retention score can be expressed as noisy-condition accuracy divided by clean-condition accuracy. Also report the absolute percentage-point drop. Retention by itself can be misleading if clean accuracy is low, so raw accuracy and absolute degradation must always accompany it.

## 7.3 Error analysis

Label failed predictions using a consistent taxonomy: wrong table, wrong column, missing join, incorrect join condition, wrong aggregation, incorrect filter, unsupported literal, hallucinated identifier, syntax error, grouping or ordering error, unnecessary abstention, and failure to abstain. Attribute each error to retrieval, generation or verification where evidence allows. Report both overall frequency and breakdown by noise type.

## 7.4 Statistical reporting

Report sample counts for every condition and uncertainty estimates where possible. Because several noisy variants may come from one original question, comparisons should respect this pairing rather than treating every variant as independent. Bootstrap confidence intervals grouped by question or database are practical. Avoid claiming meaningful improvement based only on a small score difference without uncertainty analysis.

# 8. Experimental Comparisons and Ablations

| **Experiment**               | **Configuration**                                         | **Purpose**                                                 |
|------------------------------|-----------------------------------------------------------|-------------------------------------------------------------|
| Baseline                     | Original small model with fixed prompt.                   | Establish clean and noisy performance before adaptation.    |
| SFT                          | Baseline adapted using QLoRA on clean and noisy examples. | Measure the effect of supervised adaptation.                |
| SFT + DPO                    | SFT checkpoint further trained using preference pairs.    | Measure additional value from preference alignment.         |
| Verifier only                | Baseline or adapted model with deterministic checks.      | Measure which detectable errors are caught by verification. |
| Full pipeline                | SFT + DPO + verifier.                                     | Measure combined system behaviour.                          |
| Noise-specific evaluation    | Report by category and severity.                          | Identify the conditions that remain difficult.              |
| Held-out database evaluation | Test on databases excluded from training.                 | Measure schema generalization.                              |
| Oracle retrieval             | Provide all relevant schema evidence.                     | Separate retrieval limitations from generation limitations. |

Further ablations may compare clean-only SFT with mixed clean/noisy SFT, preference pairs with and without hard negatives, different noise proportions, and alternative verifier policies. If two models are used, repeat the most important experiments for both. Keep test conditions and decoding settings fixed.

# 9. Expected Outcomes and Contributions

The project should produce evidence rather than assume in advance that every component will improve every metric. Expected contributions include:

- A controlled benchmark and clear taxonomy for schema retrieval noise in NL-to-SQL.

- A reproducible measurement of how small models degrade under different noise categories and severity levels.

- An SFT methodology that exposes models to noisy contexts and teaches grounded SQL generation and appropriate abstention.

- A preference-alignment study comparing grounded responses with realistic hallucinated or unsupported alternatives.

- A layered verifier that separates parsing, schema validation, execution and value-grounding diagnostics.

- An empirical account of trade-offs among accuracy, robustness, abstention, latency and resource use.

The contribution should be framed as an evaluated methodology, not as a claim that a particular model or tool completely solves NL-to-SQL. Its research value lies in the benchmark, the controlled comparisons, and the separation of retrieval quality, model generation and deterministic verification.

# 10. Risks, Limitations and Mitigation

| **Risk or limitation**             | **Why it matters**                                              | **Mitigation**                                                                 |
|------------------------------------|-----------------------------------------------------------------|--------------------------------------------------------------------------------|
| Synthetic noise may be unrealistic | Artificial perturbations may not reflect real retrieval errors. | Base perturbations on observed retrieval failures and manually review samples. |
| Dataset leakage                    | Near-duplicate variants can inflate results.                    | Keep variants together and hold out databases where possible.                  |
| Ambiguous reference SQL            | More than one query may be correct.                             | Use execution checks and manual review of ambiguous cases.                     |
| Execution score limitations        | Different wrong queries can return identical results.           | Combine execution accuracy with exact match, schema checks and error analysis. |
| Verifier over-rejection            | Legitimate constructs may fall outside the verifier's support.  | Declare the supported dialect and flag uncertain cases.                        |
| Fuzzy matching changes intent      | Similar values are not always interchangeable.                  | Use matching for warnings, not silent corrections.                             |
| Noisy preference pairs             | Incorrect comparisons can teach the wrong behaviour.            | Review pair quality and document preference criteria.                          |
| Limited compute                    | Fine-tuning and repeated evaluation may exceed resources.       | Use quantization, adapters, smaller batches and staged experiments.            |
| Limited generalization             | One benchmark may not represent production databases.           | Use held-out databases and report dataset-specific conclusions.                |

# 11. Safety, Privacy and Operational Considerations

Generated SQL must be treated as untrusted input. Use read-only database permissions, statement allowlists, timeouts, row limits and isolated database copies. Reject data modification and schema modification statements. Do not expose sensitive database contents to a model unless the deployment has suitable privacy and access controls.

A parser and verifier are not, by themselves, a complete security boundary. They do not replace database permissions, sandboxing, monitoring or human review for consequential operations. The project should clearly distinguish benchmark verification from production-grade security assurance.

# 12. Four-Week Work Plan

| **Week**                        | **Activities**                                                                                                                                                                            | **Deliverables**                                                                                          |
|---------------------------------|-------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------|-----------------------------------------------------------------------------------------------------------|
| 1 — Research foundation         | Review NL-to-SQL, schema linking, retrieval noise, small models and parameter-efficient tuning. Select dataset and model. Normalize schemas. Define splits, SQL scope and noise taxonomy. | Problem definition, literature notes, dataset inventory, canonical schema format and evaluation protocol. |
| 2 — Benchmark and baseline      | Create clean and noisy contexts. Validate perturbations. Run baseline on clean, noisy and oracle contexts. Measure retrieval recall and categorize errors.                                | Versioned benchmark, baseline results, noise-severity report and initial error analysis.                  |
| 3 — Adaptation and verification | Prepare SFT examples. Fine-tune with QLoRA. Construct and review preference pairs. Run DPO if feasible. Evaluate verifier layers.                                                         | SFT checkpoint, preference dataset, DPO comparison where feasible, verifier test results.                 |
| 4 — Final evaluation and report | Run final comparisons and ablations. Calculate metrics and uncertainty. Analyze failures, latency and trade-offs. Prepare report and demonstration.                                       | Final tables and plots, limitations, reproducibility notes, report and presentation.                      |

Prioritize a valid benchmark and baseline before attempting every advanced component. If compute or time is limited, complete the benchmark, baseline, QLoRA adaptation and verifier evaluation first. Treat DPO as an extension rather than compromising the quality of the core experiments.

# 13. Suggested Research Report Structure

1.  Abstract — summarize the problem, approach, experiments and principal findings.

2.  Introduction — explain NL-to-SQL, schema retrieval challenges, research gap, objectives and contributions.

3.  Literature Review — discuss text-to-SQL, schema linking, retrieval, small language models, parameter-efficient tuning, preference optimization and SQL verification.

4.  Problem Formulation — define the task, schema context, noise categories, answerability and assumptions.

5.  Dataset and Benchmark Construction — describe sources, normalization, splits, perturbation rules, severity and quality controls.

6.  Proposed Methodology — explain the pipeline, model, prompt, QLoRA SFT, preference-pair design, DPO, verifier and abstention policy.

7.  Experimental Setup — report hardware, model revisions, training configuration, decoding, SQL dialect and evaluation protocol.

8.  Results — present clean, noisy and oracle performance, noise-specific analysis, ablations, efficiency and uncertainty.

9.  Discussion — interpret findings, failure cases, retrieval-versus-generation attribution and trade-offs.

10. Limitations and Future Work — discuss dataset coverage, noise realism, dialect support, verifier scope and deployment issues.

11. Conclusion — answer the research questions and summarize demonstrated contributions.

# 14. Demonstration Design

A useful demonstration should make schema noise visible. The user enters a natural-language question and selects a database. The interface displays the retrieved schema context and allows a controlled noise condition to be selected for research experiments. It then displays the generated SQL, individual verifier results and final status.

Demonstrate the same question under three conditions: clean context, noisy context containing irrelevant or near-match elements, and context where a required schema element is omitted. Show when the model produces a grounded query, when verification detects an invalid identifier, and when abstention is appropriate. Make clear that passing mechanical checks does not guarantee semantic correctness.

Keep reference SQL and expected results hidden from the model during inference. They are evaluation ground truth and should only be used by the evaluation process.

# 15. Decisions to Finalize Before Implementation

- Choose the primary benchmark and confirm licensing and database access.

- Choose the SQL dialect and define supported query constructs.

- Select the primary small language model based on hardware, license, context length and fine-tuning support.

- Choose database-held-out and question-held-out evaluation splits.

- Document noise categories and severity rules before model comparisons.

- Define a consistent abstention format and identify insufficient-context examples.

- Specify which verifier checks reject, flag or accept a query; avoid silent semantic rewriting.

- Maintain an experiment log containing model revision, random seed, prompt, dataset version, training configuration and verifier version.

# 16. Conclusion

Noise-Aware Text-to-SQL Generation with Small Language Models investigates a practical weakness in retrieval-augmented database question answering: the schema context provided to a model is not always complete or reliable. The proposed methodology combines controlled benchmark construction, robustness evaluation, parameter-efficient supervised fine-tuning, preference-based alignment and deterministic SQL verification.

The design aims to establish not only whether the complete system improves, but why it improves and where it continues to fail. By separating retrieval quality, model generation, verification outcomes and abstention behaviour, the study offers a more informative assessment than a single execution-accuracy score. A strong final project will provide reproducible experiments across clean, noisy and held-out schema conditions, together with an honest account of limitations and practical trade-offs.
