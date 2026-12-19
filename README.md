
# SENTRA 🚑
### Intelligent Hospital Recommendation & Emergency Pre-Notification System

> **Right Hospital. Right Resources. Ready Before Arrival.**

SENTRA is an intelligent emergency healthcare coordination platform designed to help ambulance personnel identify the most medically suitable hospital for road accident victims.

Instead of simply recommending the nearest hospital, SENTRA evaluates patient requirements, hospital facilities, resource availability and estimated travel time to recommend an appropriate destination.

The platform goes a step further by introducing a hospital acceptance mechanism and pre-arrival notification system, enabling receiving hospitals to confirm their ability to accept a patient and prepare for their arrival.

---

## 📌 1. Theme

**Emergency Care that Saves Crash Victims**

SENTRA aligns with the theme of improving post-crash emergency response through intelligent hospital selection, ambulance–hospital coordination and advance hospital notification.

The project focuses on reducing delays associated with unsuitable hospital selection and improving coordination between emergency responders and healthcare facilities.

---

## 🚨 2. Problem Definition

In road accident emergencies, the nearest hospital is not necessarily the most appropriate hospital for an injured person. It may lack essential trauma-care facilities, specialist availability, ICU capacity or other resources required for treatment.

Additionally, limited visibility into hospital availability and the absence of timely pre-arrival communication can create coordination gaps between ambulances and receiving hospitals.

SENTRA addresses these challenges through an intelligent, resource-aware and acceptance-based hospital recommendation system.

---

## 👥 3. Road Users and Place

### Target Beneficiaries

- **Accident Victims:** People injured in road accidents who require timely and appropriate medical attention.
- **Ambulance Personnel:** Emergency responders who need reliable information to select suitable hospitals.
- **Hospitals:** Government and private healthcare facilities that need advance information about incoming emergency patients.
- **Emergency Coordination Authorities:** Organisations responsible for coordinating ambulance services and emergency healthcare resources.

### Intended Deployment Locations

- Urban areas with multiple hospitals.
- Highways and accident-prone road corridors.
- Areas where hospitals have varying levels of trauma-care facilities.
- Regions where ambulance–hospital coordination can be improved.

The initial prototype will use simulated hospital data and emergency scenarios.

---

## 💡 4. Proposed Solution

SENTRA introduces three interconnected components:

### A. Intelligent Hospital Recommendation Engine

The system evaluates nearby hospitals based on:

- Patient's preliminary medical requirements.
- Availability of relevant medical facilities.
- ICU and emergency resource availability.
- Specialist and trauma-care capabilities.
- Geographical distance and estimated road travel time.

Hospitals that fail to meet essential medical requirements are filtered out. The remaining eligible hospitals are ranked using a weighted suitability-scoring algorithm.

### B. Hospital Acceptance and Dynamic Reallocation

Unlike basic hospital navigation systems, SENTRA does not assume that a hospital can receive a patient simply because it has suitable facilities.

The system sends an emergency acceptance request to the recommended hospital.

- **Accepted:** The hospital confirms its ability to receive the patient.
- **Rejected:** The system proceeds to the next eligible hospital.
- **Pending:** The system waits for a configurable response period and escalates if no response is received.

This creates an acceptance-based hospital allocation mechanism.

### C. Hospital Pre-Arrival Notification

After hospital acceptance, SENTRA sends an advance notification to the receiving hospital.

The notification includes:

- Temporary patient identification.
- Preliminary injury information.
- Number of incoming patients.
- Relevant medical observations.
- Estimated ambulance arrival time.
- Ambulance location and status.

This enables the hospital to coordinate its emergency team and prepare relevant resources before the patient's arrival.

---

## ⭐ 5. Novelty and Unique Selling Proposition

### Beyond Finding the Nearest Hospital

Traditional hospital-search approaches primarily focus on geographical proximity.

SENTRA focuses on finding a hospital that is:

1. Medically appropriate for the patient's preliminary requirements.
2. Equipped with the necessary facilities and resources.
3. Accessible within a reasonable travel time.
4. Willing and able to confirm acceptance.
5. Informed about the incoming patient before arrival.

### Our Key Differentiators

| Conventional Approach | SENTRA |
|---|---|
| Nearest hospital recommendation | Medical suitability-based recommendation |
| Static hospital information | Time-stamped resource availability |
| Destination recommendation | Hospital acceptance confirmation |
| Fixed destination selection | Alternative hospital reallocation |
| Basic ambulance navigation | Ambulance–hospital coordination |
| Limited advance communication | Structured pre-arrival notification |

**Our USP:**

SENTRA goes beyond identifying the nearest hospital. It intelligently identifies suitable hospitals based on medical requirements and resource availability, obtains receiving-hospital confirmation, and enables advance emergency preparation through pre-arrival notifications.

---

## ❤️ 6. Road Safety Impact

SENTRA aims to improve the post-crash emergency response process by reducing coordination delays and helping accident victims reach appropriate healthcare facilities.

### Expected Impact

- Reduce delays associated with unsuitable hospital selection.
- Improve visibility into hospital resource availability.
- Reduce uncertainty through hospital acceptance confirmation.
- Enable hospitals to prepare before ambulance arrival.
- Improve communication between ambulance personnel and hospitals.
- Support more organised emergency resource allocation.

### Evaluation Metrics

| Metric | Evaluation |
|---|---|
| Recommendation Processing Time | Time taken to generate hospital recommendations |
| Hospital Acceptance Time | Time taken to obtain hospital confirmation |
| Reallocation Time | Time required to identify an alternative hospital |
| Medical Suitability | Whether recommended hospitals meet defined requirements |
| ETA Accuracy | Difference between estimated and simulated travel time |
| Notification Delivery Time | Time taken to deliver hospital pre-alerts |

The prototype will evaluate improvements in coordination and response efficiency. Actual reductions in mortality or injury severity would require real-world deployment and clinical validation.

---

## 📊 7. Evidence and Background

The project is motivated by the increasing severity of road accidents and the importance of timely emergency medical care.

According to the Ministry of Road Transport and Highways' *Road Accidents in India 2024* report, road crash severity reached approximately 36.3 deaths per 100 accidents in 2024, compared with 21.6 in 2005.

This highlights the importance of strengthening post-crash emergency response and healthcare coordination.

### Proposed Evidence Sources

- [Ministry of Road Transport and Highways (MoRTH)](https://morth.nic.in/) – Road Accidents in India reports.
- [Ministry of Health and Family Welfare](https://mohfw.gov.in/) – Healthcare infrastructure information.
- [National Health Authority](https://nha.gov.in/) – Digital health initiatives.
- [World Health Organization](https://www.who.int/health-topics/road-safety) – Global road safety reports.

The prototype will use simulated hospital availability and patient records. Real hospital resource information will require authorised institutional partnerships or verified integrations.

---

## ⚙️ 8. Feasibility and Deployment

SENTRA is designed as a software-based coordination platform that can initially be demonstrated using simulated hospital data.

### Potential Deployment Stakeholders

- Government and private hospitals.
- Ambulance service providers.
- Emergency medical response organisations.
- State and regional emergency coordination authorities.

### Proposed Deployment Approach

**Phase 1 – Prototype**

Develop the hospital recommendation engine, simulated hospital database, ambulance dashboard and hospital acceptance workflow.

**Phase 2 – Pilot Integration**

Collaborate with selected hospitals and ambulance providers to integrate verified hospital resource information and test the pre-notification workflow.

**Phase 3 – Regional Deployment**

Expand the participating hospital network and integrate additional emergency coordination services.

### Estimated Prototype Cost

The prototype can be developed using open-source technologies and free development tiers, subject to service limits.

| Component | Proposed Cost |
|---|---|
| Frontend Development | Open-source |
| Backend Development | Open-source |
| Database | Free development tier |
| Mapping | OpenStreetMap |
| Routing | OSRM |
| Hosting | Free tier / low-cost hosting |
| Testing | Simulated datasets |

The initial software prototype can be developed with minimal infrastructure expenditure. Actual deployment costs will depend on hosting requirements, integrations, communication services and institutional partnerships.

---

## 🏗️ Technical Architecture

SENTRA follows a modular architecture consisting of frontend interfaces, backend services, a hospital recommendation engine, a central database and geographical routing services.

### System Workflow

```text
Ambulance / Emergency Responder
              |
              v
     Patient Registration
              |
              v
        FastAPI Backend
              |
              v
    Hospital Database Query
              |
              v
   Intelligent Matching Engine
              |
       +------+------+
       |             |
       v             v
 Medical Filtering  Route & ETA
       |             |
       +------+------+
              |
              v
     Hospital Ranking
              |
              v
   Hospital Acceptance Request
              |
       +------+------+
       |             |
       v             v
    Accepted       Rejected
       |             |
       v             v
 Hospital Pre-     Next Eligible
 Notification       Hospital
       |
       v
 Ambulance Destination
```

### Technology Stack

| Layer | Technology |
|---|---|
| Frontend | React |
| Backend | Python, FastAPI |
| Database | PostgreSQL |
| Maps | Leaflet |
| Geographical Data | OpenStreetMap |
| Routing | OSRM |
| Real-time Communication | WebSockets |
| Authentication | JWT / Role-Based Access |
| Deployment | Render / Railway or equivalent |

---

## 🧠 Hospital Recommendation Algorithm

The recommendation engine uses a two-stage approach.

### Stage 1: Constraint-Based Filtering

Hospitals are evaluated against essential medical requirements. Hospitals that cannot meet mandatory requirements are excluded from eligible recommendations.

### Stage 2: Weighted Suitability Ranking

The remaining hospitals are ranked using the proposed scoring formula:

\[
S(H)=0.35M+0.25R+0.20T+0.20A
\]

Where:

- **M:** Medical facility match.
- **R:** Resource availability.
- **T:** Travel-time suitability.
- **A:** Acceptance status.

The initial weights are configurable design parameters and will be tested using simulated scenarios.

Hospital acceptance is also enforced as a separate confirmation condition. A pending or rejected hospital cannot be presented as a confirmed destination.

---

## 🗄️ Database Structure

The proposed PostgreSQL database includes:

| Table | Description |
|---|---|
| `hospitals` | Hospital profiles and locations |
| `hospital_resources` | Facilities and resource availability |
| `emergency_requests` | Emergency and patient assessment records |
| `hospital_acceptance` | Hospital responses to incoming requests |
| `ambulance_assignments` | Confirmed destination and route details |
| `notifications` | Hospital pre-alert and delivery records |

---

## 🔌 API Structure

The planned backend endpoints include:

| Endpoint | Purpose |
|---|---|
| `POST /accidents` | Register an emergency request |
| `POST /patients/assess` | Submit preliminary patient assessment |
| `GET /hospitals/nearby` | Retrieve nearby hospitals |
| `GET /hospitals/{id}/resources` | Retrieve hospital resources |
| `POST /matching/recommend` | Generate hospital recommendations |
| `POST /acceptance/request` | Send hospital acceptance request |
| `POST /acceptance/respond` | Record hospital response |
| `GET /emergency/{id}/status` | Retrieve emergency status |
| `GET /ambulance/{id}/route` | Retrieve ambulance route |

---

## 🔐 Safety, Privacy and Reliability

SENTRA is designed as an emergency coordination and decision-support platform, not as a replacement for medical professionals or emergency dispatch authorities.

Key considerations include:

- Role-based access for ambulance personnel, hospitals and administrators.
- Secure handling of patient information.
- Encryption during data transmission and storage.
- Time-stamped hospital resource information.
- Audit logs for emergency requests and hospital responses.
- Human oversight for medical and destination decisions.
- Escalation when a suitable hospital cannot be confirmed.

The initial prototype will use synthetic patient records and simulated hospital availability.

---

## 🚀 Future Enhancements

Potential future improvements include:

- Integration with verified hospital management systems.
- Live hospital resource availability.
- Traffic-aware ambulance routing.
- Multi-victim hospital allocation.
- Emergency demand forecasting.
- Integration with existing ambulance dispatch systems.
- Secure digital patient information exchange.

**Note:** Automatic crash detection is outside the current project scope.

---

## 👥 Team

**Project:** SENTRA – Intelligent Hospital Recommendation & Emergency Pre-Notification System

**Hackathon Theme:** Emergency Care that Saves Crash Victims

### Team Members

- Medha Nautiyal
- Anmol Gupta
- Shreya Tripathi
- Ankit Kumar

---

## 📌 Project Status

This repository represents the proposed architecture and development of the SENTRA hackathon prototype.

Features described as planned or proposed will be implemented and validated progressively. Real-world hospital integrations and live resource availability require authorised institutional collaboration.

---

## 🌍 Our Vision

We believe emergency healthcare coordination should begin before a patient reaches the hospital.

SENTRA aims to transform hospital selection from a simple nearest-hospital search into an intelligent, resource-aware and acceptance-based coordination process.

### Right Hospital. Right Resources. Ready Before Arrival.
