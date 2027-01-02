# DR-Intelligence (DRIT): Related Work

Twenty published works related to DR-Intelligence, each checked against a publisher, USENIX, Crossref, arXiv, or Open Library record (see the verification log at the end). Pages, volumes, and issues appear only where a fetched record confirmed them. BibTeX for all of them is in [references.bib](references.bib).

None of these works evaluate DR-Intelligence. The "Relation" lines explain where DRIT borrows an idea or differs from it.

## (a) Works grouped by topic

### 1. Disaster recovery planning for cloud / multi-cloud systems

- **Wood, T., Cecchet, E., Ramakrishnan, K. K., Shenoy, P., Van der Merwe, J., Venkataramani, A.**, "Disaster Recovery as a Cloud Service: Economic Benefits & Deployment Challenges", *2nd USENIX Workshop on Hot Topics in Cloud Computing (HotCloud 10)*, 2010. [USENIX](https://www.usenix.org/conference/hotcloud-10/disaster-recovery-cloud-service-economic-benefits-deployment-challenges)
  Relation: This paper frames cloud DR as a cost trade-off between RPO/RTO and standby resources. DRIT's three strategy types (`backup_restore`, `warm_standby`, `full_standby`) sit on that trade-off.
- **Khoshkholghi, M. A., Abdullah, A., Latip, R., Subramaniam, S., Othman, M.**, "Disaster Recovery in Cloud Computing: A Survey", *Computer and Information Science*, 2014. [doi:10.5539/cis.v7n4p39](https://doi.org/10.5539/cis.v7n4p39)
  Relation: This survey defines the RTO/RPO vocabulary and the cloud DR solution families that DRIT's strategy model formalises.
- **Alshammari, M. M., Alwan, A. A., Nordin, A., Al-Shaikhli, I. F.**, "Disaster recovery in single-cloud and multi-cloud environments: Issues and challenges", *2017 4th IEEE International Conference on Engineering Technologies and Applied Sciences (ICETAS)*, 2017. [doi:10.1109/ICETAS.2017.8277868](https://doi.org/10.1109/ICETAS.2017.8277868)
  Relation: It lists open problems in multi-cloud DR, such as provider heterogeneity and cross-cloud replication, which are the setting DRIT targets.

### 2. Cost-optimal DR strategy selection under RTO/RPO/budget constraints

- **Keeton, K., Santos, C., Beyer, D., Chase, J., Wilkes, J.**, "Designing for Disasters", *3rd USENIX Conference on File and Storage Technologies (FAST 04)*, 2004, pp. 59–72. [USENIX](https://www.usenix.org/legacy/events/fast04/tech/keeton.html)
  Relation: This is the closest prior work to DRIT's optimizer. It automatically selects DR designs (tape backup, remote mirroring, site failover, reconstruction) that minimise financial cost, including outage and data-loss penalties, across disaster scenarios.
- **Alhazmi, O. H., Malaiya, Y. K.**, "Evaluating disaster recovery plans using the cloud", *2013 Proceedings Annual Reliability and Maintainability Symposium (RAMS)*, 2013. [doi:10.1109/RAMS.2013.6517700](https://doi.org/10.1109/RAMS.2013.6517700)
  Relation: It compares DR plans quantitatively on cost against RTO/RPO, the same kind of evaluation DRIT runs before it chooses a strategy.

### 3. Dependency-aware recovery, dependency graphs, blast radius

- **Luo, S., Xu, H., Lu, C., Ye, K., Xu, G., Zhang, L., Ding, Y., He, J., Xu, C.**, "Characterizing Microservice Dependency and Performance: Alibaba Trace Analysis", *Proceedings of the ACM Symposium on Cloud Computing (SoCC '21)*, 2021, pp. 412–426. [doi:10.1145/3472883.3487003](https://doi.org/10.1145/3472883.3487003)
  Relation: Its production-scale measurements of microservice call-dependency graphs give empirical grounding for DRIT's service dependency graph and recovery-order analysis.
- **Gunawi, H. S., Hao, M., Suminto, R. O., Laksono, A., Satria, A. D., Adityatama, J., Eliazar, K. J.**, "Why Does the Cloud Stop Computing? Lessons from Hundreds of Service Outages", *Proceedings of the Seventh ACM Symposium on Cloud Computing (SoCC '16)*, 2016, pp. 1–16. [doi:10.1145/2987550.2987583](https://doi.org/10.1145/2987550.2987583)
  Relation: This outage study documents root causes, cascading failures and failed failovers. It motivates DRIT's blast-radius analysis and its emphasis on checking that failover actually works.

### 4. Continuous validation of recoverability / DR testing

- **Krishnan, K.**, "Weathering the Unexpected", *ACM Queue*, 2012. [doi:10.1145/2367376.2371516](https://doi.org/10.1145/2367376.2371516) (practitioner magazine article, also printed in *Communications of the ACM*, 2012, [doi:10.1145/2366316.2366332](https://doi.org/10.1145/2366316.2366332))
  Relation: It describes Google's DiRT programme of regular, planned disaster-recovery exercises, the practice that DRIT's continuous recoverability checks automate.

### 5. Chaos engineering and fault injection

- **Basiri, A., Behnam, N., de Rooij, R., Hochstein, L., Kosewski, L., Reynolds, J., Rosenthal, C.**, "Chaos Engineering", *IEEE Software*, 2016. [doi:10.1109/MS.2016.60](https://doi.org/10.1109/MS.2016.60)
  Relation: It sets out the chaos-engineering method (steady-state hypothesis, real-world events, experiments in production) that DRIT's fault-injection scenarios follow.
- **Heorhiadi, V., Rajagopalan, S., Jamjoom, H., Reiter, M. K., Sekar, V.**, "Gremlin: Systematic Resilience Testing of Microservices", *2016 IEEE 36th International Conference on Distributed Computing Systems (ICDCS)*, 2016. [doi:10.1109/ICDCS.2016.11](https://doi.org/10.1109/ICDCS.2016.11)
  Relation: It injects failures systematically at the network layer between microservices and checks recovery assertions, which is close to how DRIT validates recovery behaviour across dependencies.

### 6. Digital twins for IT/cloud systems

- **Grieves, M., Vickers, J.**, "Digital Twin: Mitigating Unpredictable, Undesirable Emergent Behavior in Complex Systems", in *Transdisciplinary Perspectives on Complex Systems*, Springer, 2017 (online 2016), pp. 85–113. [doi:10.1007/978-3-319-38756-7_4](https://doi.org/10.1007/978-3-319-38756-7_4)
  Relation: This is the foundational definition of a digital twin as a virtual counterpart used to predict emergent behaviour. DRIT applies the concept to predict recovery outcomes.
- **Tao, F., Zhang, H., Liu, A., Nee, A. Y. C.**, "Digital Twin in Industry: State-of-the-Art", *IEEE Transactions on Industrial Informatics*, 2019. [doi:10.1109/TII.2018.2873186](https://doi.org/10.1109/TII.2018.2873186)
  Relation: This widely cited survey of digital-twin concepts and architectures is background for DRIT's twin model and its synchronisation with observed state.
- **Almasan, P., Ferriol-Galmes, M., Paillisse, J., Suarez-Varela, J., Perino, D., Lopez, D., et al.**, "Network Digital Twin: Context, Enabling Technologies, and Opportunities", *IEEE Communications Magazine*, 2022. [doi:10.1109/MCOM.001.2200012](https://doi.org/10.1109/MCOM.001.2200012)
  Relation: It carries digital twins over from manufacturing to IT and network infrastructure, where a twin is used for what-if prediction, which is the role DRIT's twin plays for DR plans.

### 7. Fencing, split-brain prevention, failover correctness, reconciliation

- **Burrows, M.**, "The Chubby Lock Service for Loosely-Coupled Distributed Systems", *7th USENIX Symposium on Operating Systems Design and Implementation (OSDI 06)*, 2006. [USENIX](https://www.usenix.org/conference/osdi-06/chubby-lock-service-loosely-coupled-distributed-systems)
  Relation: Chubby's leases and lock sequencers are an early production form of fencing. DRIT's fencing step uses the same idea to keep a deposed primary from accepting writes after failover.
- **Ongaro, D., Ousterhout, J.**, "In Search of an Understandable Consensus Algorithm", *2014 USENIX Annual Technical Conference (USENIX ATC 14)*, 2014. [USENIX](https://www.usenix.org/conference/atc14/technical-sessions/presentation/ongaro)
  Relation: Raft's term-based leader election and log-matching safety rules are the standard reference for avoiding split-brain, the failure DRIT's failover-safety checks guard against.
- **Kleppmann, M.**, *Designing Data-Intensive Applications: The Big Ideas Behind Reliable, Scalable, and Maintainable Systems*, O'Reilly Media, 2017. ISBN 9781449373320. [Open Library](https://openlibrary.org/isbn/9781449373320)
  Relation: The book covers fencing tokens, replication lag and failover pitfalls such as split brain and lost writes. It is the textbook reference for DRIT's fencing and post-failover reconciliation design.
- **Shapiro, M., Preguiça, N., Baquero, C., Zawirski, M.**, "Conflict-Free Replicated Data Types", *Stabilization, Safety, and Security of Distributed Systems (SSS 2011)*, LNCS, Springer, 2011. [doi:10.1007/978-3-642-24550-3_29](https://doi.org/10.1007/978-3-642-24550-3_29)
  Relation: CRDTs merge divergent replicas automatically. DRIT takes a different route for its banking ledger: it compares the two copies transaction by transaction and replays primary-only transactions before failback.

### 8. Conformal prediction

- **Angelopoulos, A. N., Bates, S.**, "Conformal Prediction: A Gentle Introduction", *Foundations and Trends in Machine Learning*, 2023. [doi:10.1561/2200000101](https://doi.org/10.1561/2200000101) (preprint: [arXiv:2107.07511](https://arxiv.org/abs/2107.07511), "A Gentle Introduction to Conformal Prediction and Distribution-Free Uncertainty Quantification")
  Relation: It is a practical guide to split conformal prediction, the method DRIT's digital twin uses (`twin.py`, `conformal_interval`) to put intervals on predicted RTO.
- **Vovk, V., Gammerman, A., Shafer, G.**, *Algorithmic Learning in a Random World*, Springer, 2022. [doi:10.1007/978-3-031-06649-8](https://doi.org/10.1007/978-3-031-06649-8)
  Relation: This book is the original theoretical treatment of conformal prediction and its exchangeability-based coverage guarantee, which DRIT's prediction intervals rely on.

### 9. Reproducible evidence / tamper-evident audit logs

- **Schneier, B., Kelsey, J.**, "Secure audit logs to support computer forensics", *ACM Transactions on Information and System Security*, 1999. [doi:10.1145/317087.317089](https://doi.org/10.1145/317087.317089)
  Relation: It introduces hash-chained, forward-secure log entries that make tampering detectable. This is the basis of DRIT's hash-chained evidence ledger.

## (b) BibTeX

```bibtex
@inproceedings{wood2010disaster,
  author    = {Timothy Wood and Emmanuel Cecchet and K. K. Ramakrishnan and Prashant Shenoy and Jacobus Van der Merwe and Arun Venkataramani},
  title     = {Disaster Recovery as a Cloud Service: Economic Benefits \& Deployment Challenges},
  booktitle = {2nd USENIX Workshop on Hot Topics in Cloud Computing (HotCloud 10)},
  publisher = {USENIX Association},
  address   = {Boston, MA},
  year      = {2010},
  url       = {https://www.usenix.org/conference/hotcloud-10/disaster-recovery-cloud-service-economic-benefits-deployment-challenges}
}

@article{khoshkholghi2014disaster,
  author  = {Mohammad Ali Khoshkholghi and Azizol Abdullah and Rohaya Latip and Shamala Subramaniam and Mohamed Othman},
  title   = {Disaster Recovery in Cloud Computing: A Survey},
  journal = {Computer and Information Science},
  year    = {2014},
  doi     = {10.5539/cis.v7n4p39}
}

@inproceedings{alshammari2017disaster,
  author    = {Mohammad M. Alshammari and Ali A. Alwan and Azlin Nordin and Imad Fakhri Al-Shaikhli},
  title     = {Disaster recovery in single-cloud and multi-cloud environments: Issues and challenges},
  booktitle = {2017 4th IEEE International Conference on Engineering Technologies and Applied Sciences (ICETAS)},
  year      = {2017},
  doi       = {10.1109/ICETAS.2017.8277868}
}

@inproceedings{keeton2004designing,
  author    = {Kimberley Keeton and Cipriano Santos and Dirk Beyer and Jeffrey Chase and John Wilkes},
  title     = {Designing for Disasters},
  booktitle = {3rd USENIX Conference on File and Storage Technologies (FAST 04)},
  publisher = {USENIX Association},
  year      = {2004},
  pages     = {59--72},
  url       = {https://www.usenix.org/legacy/events/fast04/tech/keeton.html}
}

@inproceedings{alhazmi2013evaluating,
  author    = {Omar H. Alhazmi and Yashwant K. Malaiya},
  title     = {Evaluating disaster recovery plans using the cloud},
  booktitle = {2013 Proceedings Annual Reliability and Maintainability Symposium (RAMS)},
  year      = {2013},
  doi       = {10.1109/RAMS.2013.6517700}
}

@inproceedings{luo2021characterizing,
  author    = {Shutian Luo and Huanle Xu and Chengzhi Lu and Kejiang Ye and Guoyao Xu and Liping Zhang and Yu Ding and Jian He and Chengzhong Xu},
  title     = {Characterizing Microservice Dependency and Performance: Alibaba Trace Analysis},
  booktitle = {Proceedings of the ACM Symposium on Cloud Computing (SoCC '21)},
  publisher = {ACM},
  year      = {2021},
  pages     = {412--426},
  doi       = {10.1145/3472883.3487003}
}

@inproceedings{gunawi2016why,
  author    = {Haryadi S. Gunawi and Mingzhe Hao and Riza O. Suminto and Agung Laksono and Anang D. Satria and Jeffry Adityatama and Kurnia J. Eliazar},
  title     = {Why Does the Cloud Stop Computing? Lessons from Hundreds of Service Outages},
  booktitle = {Proceedings of the Seventh ACM Symposium on Cloud Computing (SoCC '16)},
  publisher = {ACM},
  year      = {2016},
  pages     = {1--16},
  doi       = {10.1145/2987550.2987583}
}

@article{krishnan2012weathering,
  author  = {Kripa Krishnan},
  title   = {Weathering the Unexpected},
  journal = {ACM Queue},
  year    = {2012},
  doi     = {10.1145/2367376.2371516},
  note    = {Practitioner magazine article; also published in Communications of the ACM, 2012, doi:10.1145/2366316.2366332}
}

@article{basiri2016chaos,
  author  = {Ali Basiri and Niosha Behnam and Ruud de Rooij and Lorin Hochstein and Luke Kosewski and Justin Reynolds and Casey Rosenthal},
  title   = {Chaos Engineering},
  journal = {IEEE Software},
  year    = {2016},
  doi     = {10.1109/MS.2016.60}
}

@inproceedings{heorhiadi2016gremlin,
  author    = {Victor Heorhiadi and Shriram Rajagopalan and Hani Jamjoom and Michael K. Reiter and Vyas Sekar},
  title     = {Gremlin: Systematic Resilience Testing of Microservices},
  booktitle = {2016 IEEE 36th International Conference on Distributed Computing Systems (ICDCS)},
  year      = {2016},
  doi       = {10.1109/ICDCS.2016.11}
}

@incollection{grieves2017digital,
  author    = {Michael Grieves and John Vickers},
  title     = {Digital Twin: Mitigating Unpredictable, Undesirable Emergent Behavior in Complex Systems},
  booktitle = {Transdisciplinary Perspectives on Complex Systems},
  publisher = {Springer International Publishing},
  address   = {Cham},
  year      = {2017},
  pages     = {85--113},
  doi       = {10.1007/978-3-319-38756-7_4},
  note      = {Published online 2016}
}

@article{tao2019digital,
  author  = {Fei Tao and He Zhang and Ang Liu and A. Y. C. Nee},
  title   = {Digital Twin in Industry: State-of-the-Art},
  journal = {IEEE Transactions on Industrial Informatics},
  year    = {2019},
  doi     = {10.1109/TII.2018.2873186}
}

@article{almasan2022network,
  author  = {Paul Almasan and Miquel Ferriol-Galmes and Jordi Paillisse and Jose Suarez-Varela and Diego Perino and Diego Lopez and Antonio Agustin Pastor Perales and Paul Harvey and Laurent Ciavaglia and Leon Wong and Vishnu Ram and Shihan Xiao and Xiang Shi and Xiangle Cheng and Albert Cabellos-Aparicio and Pere Barlet-Ros},
  title   = {Network Digital Twin: Context, Enabling Technologies, and Opportunities},
  journal = {IEEE Communications Magazine},
  year    = {2022},
  doi     = {10.1109/MCOM.001.2200012}
}

@article{angelopoulos2023conformal,
  author  = {Anastasios N. Angelopoulos and Stephen Bates},
  title   = {Conformal Prediction: A Gentle Introduction},
  journal = {Foundations and Trends in Machine Learning},
  year    = {2023},
  doi     = {10.1561/2200000101},
  note    = {Preprint: arXiv:2107.07511, "A Gentle Introduction to Conformal Prediction and Distribution-Free Uncertainty Quantification"}
}

@book{vovk2022algorithmic,
  author    = {Vladimir Vovk and Alexander Gammerman and Glenn Shafer},
  title     = {Algorithmic Learning in a Random World},
  publisher = {Springer},
  year      = {2022},
  doi       = {10.1007/978-3-031-06649-8}
}

@inproceedings{burrows2006chubby,
  author    = {Mike Burrows},
  title     = {The Chubby Lock Service for Loosely-Coupled Distributed Systems},
  booktitle = {7th USENIX Symposium on Operating Systems Design and Implementation (OSDI 06)},
  publisher = {USENIX Association},
  address   = {Seattle, WA},
  year      = {2006},
  url       = {https://www.usenix.org/conference/osdi-06/chubby-lock-service-loosely-coupled-distributed-systems}
}

@inproceedings{ongaro2014search,
  author    = {Diego Ongaro and John Ousterhout},
  title     = {In Search of an Understandable Consensus Algorithm},
  booktitle = {2014 USENIX Annual Technical Conference (USENIX ATC 14)},
  publisher = {USENIX Association},
  year      = {2014},
  url       = {https://www.usenix.org/conference/atc14/technical-sessions/presentation/ongaro}
}

@book{kleppmann2017designing,
  author    = {Martin Kleppmann},
  title     = {Designing Data-Intensive Applications: The Big Ideas Behind Reliable, Scalable, and Maintainable Systems},
  publisher = {O'Reilly Media},
  year      = {2017},
  isbn      = {9781449373320},
  url       = {https://openlibrary.org/isbn/9781449373320}
}

@inproceedings{shapiro2011conflict,
  author    = {Marc Shapiro and Nuno Pregui{\c{c}}a and Carlos Baquero and Marek Zawirski},
  title     = {Conflict-Free Replicated Data Types},
  booktitle = {Stabilization, Safety, and Security of Distributed Systems (SSS 2011)},
  series    = {Lecture Notes in Computer Science},
  publisher = {Springer},
  year      = {2011},
  doi       = {10.1007/978-3-642-24550-3_29}
}

@article{schneier1999secure,
  author  = {Bruce Schneier and John Kelsey},
  title   = {Secure audit logs to support computer forensics},
  journal = {ACM Transactions on Information and System Security},
  year    = {1999},
  doi     = {10.1145/317087.317089}
}
```

## (c) Verification log

| Key | URL fetched to confirm | What was confirmed |
|---|---|---|
| wood2010disaster | https://www.usenix.org/conference/hotcloud-10/disaster-recovery-cloud-service-economic-benefits-deployment-challenges | Title, six authors, HotCloud 10, 2010 (USENIX BibTeX) |
| khoshkholghi2014disaster | https://api.crossref.org/works?query.bibliographic=Disaster+recovery+in+cloud+computing+a+survey+Prakash&rows=5 | Title, five authors, journal, 2014, DOI |
| alshammari2017disaster | https://api.crossref.org/works?query.bibliographic=Alshammari+disaster+recovery+single-cloud+multi-cloud+environments+issues+challenges&rows=3 | Title, four authors, ICETAS 2017, DOI |
| keeton2004designing | https://www.usenix.org/legacy/events/fast04/tech/keeton.html | Title, five authors, FAST '04, pp. 59–72 (no DOI; USENIX page used). The page spells the first author "Kimberley" and the BibTeX keeps that spelling; check it against the PDF before submission. |
| alhazmi2013evaluating | https://api.crossref.org/works?query.bibliographic=Evaluating+disaster+recovery+plans+using+the+cloud+Alhazmi+Malaiya&rows=2 | Title, authors, RAMS 2013, DOI |
| luo2021characterizing | https://api.crossref.org/works/10.1145/3472883.3487003 | Title and subtitle, nine authors, SoCC '21, pp. 412–426, DOI |
| gunawi2016why | https://api.crossref.org/works/10.1145/2987550.2987583 | Title and subtitle, seven authors, SoCC '16, pp. 1–16, DOI |
| krishnan2012weathering | https://api.crossref.org/works?query.bibliographic=Weathering+the+Unexpected+Krishnan+ACM+Queue&rows=2 | Title, author, ACM Queue 2012 DOI and CACM 2012 DOI |
| basiri2016chaos | https://api.crossref.org/works?query.bibliographic=Chaos+Engineering+Basiri+IEEE+Software&rows=3 | Title, seven authors, IEEE Software 2016, DOI |
| heorhiadi2016gremlin | https://api.crossref.org/works?query.bibliographic=Gremlin+Systematic+Resilience+Testing+of+Microservices&rows=3 | Title, five authors, ICDCS 2016, DOI |
| grieves2017digital | https://api.crossref.org/works/10.1007/978-3-319-38756-7_4 | Title, authors, book title, Springer, print 2017 / online 2016, pp. 85–113, DOI |
| tao2019digital | https://api.crossref.org/works?query.bibliographic=Digital+Twin+in+Industry+State-of-the-Art+Tao+Zhang+Liu+Nee&rows=3 | Title, four authors, IEEE TII 2019, DOI |
| almasan2022network | https://api.crossref.org/works?query.bibliographic=Network+Digital+Twin+Context+Enabling+Technologies+and+Opportunities&rows=2 | Title, 16 authors, IEEE Communications Magazine 2022, DOI |
| angelopoulos2023conformal | https://api.crossref.org/works?query.bibliographic=Conformal+Prediction+A+Gentle+Introduction+Angelopoulos+Bates&rows=3 and https://arxiv.org/abs/2107.07511 | FnT in ML 2023 title, authors, DOI; arXiv preprint title and ID |
| vovk2022algorithmic | https://api.crossref.org/works?query.bibliographic=Algorithmic+Learning+in+a+Random+World+Vovk+Gammerman+Shafer&rows=4 | Title, three authors, Springer book 2022, DOI (Crossref gives no edition number, so none is cited) |
| burrows2006chubby | https://www.usenix.org/conference/osdi-06/chubby-lock-service-loosely-coupled-distributed-systems | Title, author, OSDI 06, 2006 (USENIX BibTeX) |
| ongaro2014search | https://www.usenix.org/conference/atc14/technical-sessions/presentation/ongaro | Title, authors, USENIX ATC 14 |
| kleppmann2017designing | https://openlibrary.org/isbn/9781449373320.json and https://openlibrary.org/authors/OL7477772A.json | Full title, O'Reilly Media, 2017, ISBN, author Martin Kleppmann (the O'Reilly page returned HTTP 403) |
| shapiro2011conflict | https://api.crossref.org/works?query.bibliographic=Conflict-free+Replicated+Data+Types+Shapiro+Preguica+Baquero+Zawirski&rows=2 | Title, four authors, SSS 2011 (LNCS), DOI |
| schneier1999secure | https://api.crossref.org/works?query.bibliographic=Secure+audit+logs+to+support+computer+forensics+Schneier+Kelsey&rows=3 | Title, authors, ACM TISSEC 1999, DOI |
