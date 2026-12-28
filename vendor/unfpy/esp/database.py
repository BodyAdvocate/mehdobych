"""ESP pump equipment repository — loads and queries pump specifications."""

import json

import numpy as np

from unfpy.core.types import ESPParams


class EquipmentRepository:
    """Repository for loading ESP pump specifications from database files."""

    def __init__(self, db_path: str = None):
        """
        Initialise repository, optionally loading from file.

        :param db_path: Path to JSON database file. Type: str
        """
        self._pumps: dict[str, ESPParams] = {}
        if db_path:
            self.load(db_path)

    def load(self, path: str) -> None:
        """
        Load pump database from JSON file.

        :param path: Path to JSON file. Type: str
        :raises FileNotFoundError: If path does not exist
        :raises ValueError: If JSON structure is invalid
        """
        with open(path, encoding='utf-8') as f:
            raw = json.load(f)
        if not isinstance(raw, dict):
            raise ValueError(f'Expected JSON object, got {type(raw).__name__}')
        for key, val in raw.items():
            self._pumps[str(key)] = self._parse_pump(str(key), val)

    def _parse_pump(self, pump_id: str, data: dict) -> ESPParams:
        """
        Parse a single pump record into ESPParams.

        :param pump_id: Pump identifier string. Type: str
        :param data: Raw dict from JSON. Type: dict
        :return: Populated ESPParams. Type: ESPParams
        """
        p = ESPParams()
        p.id = pump_id
        p.name = data.get('name', pump_id)
        p.manufacturer = data.get('manufacturer', '')
        p.source = data.get('source', '')
        p.stages_max = int(data.get('stages_max', 0))
        p.rate_max_sm3day = float(data.get('rate_max_sm3day', 0))
        p.rate_nom_sm3day = float(data.get('rate_nom_sm3day', 0))
        p.rate_opt_min_sm3day = float(data.get('rate_opt_min_sm3day', 0))
        p.rate_opt_max_sm3day = float(data.get('rate_opt_max_sm3day', 0))
        # JSON key is "freq_Hz" (case from VBA export)
        p.freq_hz = float(data.get('freq_Hz', data.get('freq_hz', 50)))
        p.eff_max = float(data.get('eff_max', 0))
        p.height_stage_m = float(data.get('height_stage_m', 0))
        p.slip_nom_rpm = float(data.get('slip_nom_rpm', 0))
        p.pressure_limit_housing_atma = float(data.get('pressure_limit_housing_atma', 0))
        # Convert mm -> m for dimensional fields
        p.d_od_m = float(data.get('d_od_mm', 0)) / 1000.0
        p.d_shaft_m = float(data.get('d_shaft_mm', 0)) / 1000.0
        p.d_motor_od_m = float(data.get('d_motor_od_mm', 0)) / 1000.0
        p.d_cas_min_m = float(data.get('d_cas_min_mm', 0)) / 1000.0
        # mm2 -> m2
        p.area_shaft_m2 = float(data.get('area_shaft_mm2', 0)) / 1e6
        # kW fields stay as kW (ESPParams stores in kW)
        p.power_limit_shaft_kw = float(data.get('power_limit_shaft_kW', 0))
        p.power_limit_shaft_high_kw = float(data.get('power_limit_shaft_high_kW', 0))
        p.power_limit_shaft_max_kw = float(data.get('power_limit_shaft_max_kW', 0))
        p.head_points = np.array(data.get('head_points', []), dtype=float)
        p.rate_points = np.array(data.get('rate_points', []), dtype=float)
        p.power_points = np.array(data.get('power_points', []), dtype=float)
        p.eff_points = np.array(data.get('eff_points', []), dtype=float)
        return p

    def get_pump(self, pump_id: str) -> ESPParams:
        """
        Retrieve pump parameters by ID.

        :param pump_id: Pump identifier. Type: str
        :return: ESPParams for the requested pump. Type: ESPParams
        :raises KeyError: If pump_id not found in repository
        """
        if pump_id not in self._pumps:
            raise KeyError(f"Pump '{pump_id}' not found in repository")
        return self._pumps[pump_id]

    def list_pumps(self) -> list:
        """
        List all available pump IDs.

        :return: Sorted list of pump ID strings. Type: list
        """
        return sorted(self._pumps.keys())

    def search(self, **filters) -> list:
        """
        Search pumps by criteria.

        Supported filter keys:
        - manufacturer (str): exact match
        - rate_min (float): pump rate_nom_sm3day >= value
        - rate_max (float): pump rate_nom_sm3day <= value
        - freq_hz (float): exact frequency match

        :param filters: Keyword filter arguments (see above). Type: kwargs
        :return: List of matching ESPParams. Type: list
        """
        results = []
        for p in self._pumps.values():
            if 'manufacturer' in filters and p.manufacturer != filters['manufacturer']:
                continue
            if 'rate_min' in filters and p.rate_nom_sm3day < filters['rate_min']:
                continue
            if 'rate_max' in filters and p.rate_nom_sm3day > filters['rate_max']:
                continue
            if 'freq_hz' in filters and p.freq_hz != filters['freq_hz']:
                continue
            results.append(p)
        return results

    def __len__(self) -> int:
        """
        Return number of pumps loaded.

        :return: Pump count. Type: int
        """
        return len(self._pumps)


# Backward-compatible alias
ESPDatabase = EquipmentRepository
