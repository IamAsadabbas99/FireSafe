-- FireSafe database schema (SQLite).

-- Generated from database/models.py with: python -m database.schema

PRAGMA foreign_keys = ON;

CREATE TABLE users (
    id INTEGER NOT NULL,
    username VARCHAR(40) NOT NULL,
    email VARCHAR(120) NOT NULL,
    full_name VARCHAR(80) NOT NULL,
    password_hash VARCHAR(255) NOT NULL,
    role VARCHAR(20) NOT NULL,
    is_active BOOLEAN NOT NULL,
    created_at DATETIME NOT NULL,
    last_login DATETIME,
    PRIMARY KEY (id),
    CONSTRAINT ck_users_role CHECK (role IN ('system_admin','building_admin','safety_officer','viewer')),
    UNIQUE (email)
);

CREATE UNIQUE INDEX ix_users_username ON users (username);

CREATE TABLE activity_log (
    id INTEGER NOT NULL,
    user_id INTEGER,
    category VARCHAR(20) NOT NULL,
    message VARCHAR(200) NOT NULL,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_activity_log_created_at ON activity_log (created_at);

CREATE TABLE buildings (
    id INTEGER NOT NULL,
    name VARCHAR(100) NOT NULL,
    address VARCHAR(200) NOT NULL,
    building_type VARCHAR(40) NOT NULL,
    description TEXT NOT NULL,
    owner_id INTEGER,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(owner_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_buildings_owner_id ON buildings (owner_id);

CREATE TABLE floors (
    id INTEGER NOT NULL,
    building_id INTEGER NOT NULL,
    level INTEGER NOT NULL,
    name VARCHAR(60) NOT NULL,
    width FLOAT NOT NULL,
    height FLOAT NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_floor_level UNIQUE (building_id, level),
    CONSTRAINT ck_floor_size CHECK (width > 0 AND height > 0),
    FOREIGN KEY(building_id) REFERENCES buildings (id) ON DELETE CASCADE
);

CREATE INDEX ix_floors_building_id ON floors (building_id);

CREATE TABLE emergency_scenarios (
    id INTEGER NOT NULL,
    building_id INTEGER NOT NULL,
    floor_id INTEGER,
    created_by INTEGER,
    name VARCHAR(100) NOT NULL,
    scenario_type VARCHAR(30) NOT NULL,
    description TEXT NOT NULL,
    is_active BOOLEAN NOT NULL,
    created_at DATETIME NOT NULL,
    updated_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(building_id) REFERENCES buildings (id) ON DELETE CASCADE,
    FOREIGN KEY(floor_id) REFERENCES floors (id) ON DELETE SET NULL,
    FOREIGN KEY(created_by) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_emergency_scenarios_building_id ON emergency_scenarios (building_id);

CREATE TABLE nodes (
    id INTEGER NOT NULL,
    building_id INTEGER NOT NULL,
    floor_id INTEGER NOT NULL,
    code VARCHAR(30) NOT NULL,
    name VARCHAR(80) NOT NULL,
    type VARCHAR(20) NOT NULL,
    x FLOAT NOT NULL,
    y FLOAT NOT NULL,
    width FLOAT NOT NULL,
    height FLOAT NOT NULL,
    capacity INTEGER,
    max_occupancy INTEGER NOT NULL,
    accessible BOOLEAN NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_node_code UNIQUE (building_id, code),
    CONSTRAINT ck_node_type CHECK (type IN ('room','corridor','stair','exit','assembly','hazard_area')),
    FOREIGN KEY(building_id) REFERENCES buildings (id) ON DELETE CASCADE,
    FOREIGN KEY(floor_id) REFERENCES floors (id) ON DELETE CASCADE
);

CREATE INDEX ix_nodes_building_id ON nodes (building_id);

CREATE INDEX ix_nodes_floor_id ON nodes (floor_id);

CREATE TABLE algorithm_executions (
    id INTEGER NOT NULL,
    building_id INTEGER,
    scenario_id INTEGER,
    user_id INTEGER,
    algorithm VARCHAR(20) NOT NULL,
    start_name VARCHAR(80) NOT NULL,
    goal_name VARCHAR(80) NOT NULL,
    vertices INTEGER NOT NULL,
    edges INTEGER NOT NULL,
    found BOOLEAN NOT NULL,
    execution_ms FLOAT NOT NULL,
    trials INTEGER NOT NULL,
    nodes_visited INTEGER NOT NULL,
    edges_explored INTEGER NOT NULL,
    path_length FLOAT NOT NULL,
    path_cost FLOAT NOT NULL,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(building_id) REFERENCES buildings (id) ON DELETE CASCADE,
    FOREIGN KEY(scenario_id) REFERENCES emergency_scenarios (id) ON DELETE SET NULL,
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_algorithm_executions_building_id ON algorithm_executions (building_id);

CREATE INDEX ix_algorithm_executions_scenario_id ON algorithm_executions (scenario_id);

CREATE INDEX ix_execution_algorithm_time ON algorithm_executions (algorithm, created_at);

CREATE TABLE edges (
    id INTEGER NOT NULL,
    building_id INTEGER NOT NULL,
    source_id INTEGER NOT NULL,
    target_id INTEGER NOT NULL,
    edge_type VARCHAR(20) NOT NULL,
    distance FLOAT NOT NULL,
    travel_time FLOAT NOT NULL,
    capacity INTEGER NOT NULL,
    accessible BOOLEAN NOT NULL,
    directed BOOLEAN NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_edge_pair UNIQUE (source_id, target_id),
    CONSTRAINT ck_edge_no_loop CHECK (source_id <> target_id),
    CONSTRAINT ck_edge_weights CHECK (distance >= 0 AND travel_time >= 0 AND capacity > 0),
    FOREIGN KEY(building_id) REFERENCES buildings (id) ON DELETE CASCADE,
    FOREIGN KEY(source_id) REFERENCES nodes (id) ON DELETE CASCADE,
    FOREIGN KEY(target_id) REFERENCES nodes (id) ON DELETE CASCADE
);

CREATE INDEX ix_edges_building_id ON edges (building_id);

CREATE INDEX ix_edges_source_id ON edges (source_id);

CREATE INDEX ix_edges_target_id ON edges (target_id);

CREATE TABLE occupants (
    id INTEGER NOT NULL,
    scenario_id INTEGER NOT NULL,
    node_id INTEGER NOT NULL,
    profile VARCHAR(20) NOT NULL,
    count INTEGER NOT NULL,
    walking_speed FLOAT NOT NULL,
    pre_movement_delay FLOAT NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT uq_occupant_group UNIQUE (scenario_id, node_id, profile),
    CONSTRAINT ck_occupant_numbers CHECK (count > 0 AND walking_speed > 0 AND pre_movement_delay >= 0),
    FOREIGN KEY(scenario_id) REFERENCES emergency_scenarios (id) ON DELETE CASCADE,
    FOREIGN KEY(node_id) REFERENCES nodes (id) ON DELETE CASCADE
);

CREATE INDEX ix_occupants_scenario_id ON occupants (scenario_id);

CREATE TABLE simulation_results (
    id INTEGER NOT NULL,
    scenario_id INTEGER NOT NULL,
    user_id INTEGER,
    algorithm VARCHAR(20) NOT NULL,
    strategy VARCHAR(20) NOT NULL,
    status VARCHAR(20) NOT NULL,
    total_occupants INTEGER NOT NULL,
    evacuated INTEGER NOT NULL,
    remaining INTEGER NOT NULL,
    completion_time FLOAT,
    average_time FLOAT,
    max_flow INTEGER NOT NULL,
    compute_ms FLOAT NOT NULL,
    result_json TEXT NOT NULL,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(scenario_id) REFERENCES emergency_scenarios (id) ON DELETE CASCADE,
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL
);

CREATE INDEX ix_simulation_results_created_at ON simulation_results (created_at);

CREATE INDEX ix_simulation_results_scenario_id ON simulation_results (scenario_id);

CREATE TABLE generated_reports (
    id INTEGER NOT NULL,
    result_id INTEGER,
    user_id INTEGER,
    title VARCHAR(200) NOT NULL,
    filename VARCHAR(80) NOT NULL,
    size_bytes INTEGER NOT NULL,
    created_at DATETIME NOT NULL,
    PRIMARY KEY (id),
    FOREIGN KEY(result_id) REFERENCES simulation_results (id) ON DELETE SET NULL,
    FOREIGN KEY(user_id) REFERENCES users (id) ON DELETE SET NULL,
    UNIQUE (filename)
);

CREATE TABLE scenario_hazards (
    id INTEGER NOT NULL,
    scenario_id INTEGER NOT NULL,
    hazard_type VARCHAR(30) NOT NULL,
    node_id INTEGER,
    edge_id INTEGER,
    floor_id INTEGER,
    x FLOAT,
    y FLOAT,
    radius FLOAT NOT NULL,
    severity INTEGER NOT NULL,
    activation_time FLOAT NOT NULL,
    capacity_limit INTEGER,
    is_active BOOLEAN NOT NULL,
    PRIMARY KEY (id),
    CONSTRAINT ck_hazard_severity CHECK (severity BETWEEN 1 AND 4),
    CONSTRAINT ck_hazard_numbers CHECK (activation_time >= 0 AND radius >= 0),
    FOREIGN KEY(scenario_id) REFERENCES emergency_scenarios (id) ON DELETE CASCADE,
    FOREIGN KEY(node_id) REFERENCES nodes (id) ON DELETE CASCADE,
    FOREIGN KEY(edge_id) REFERENCES edges (id) ON DELETE CASCADE,
    FOREIGN KEY(floor_id) REFERENCES floors (id) ON DELETE CASCADE
);

CREATE INDEX ix_scenario_hazards_scenario_id ON scenario_hazards (scenario_id);
