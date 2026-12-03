def get_aggregator(aggregation_tree, aggregator_uri):
    """
    Retrieve the aggregator configuration for a given aggregator URI.

    Parameters:
        aggregation_tree (dict): The aggregation tree structure.
        aggregator_uri (str): The URI of the aggregator to retrieve.
    Returns:
        dict: The configuration of the requested aggregator.
    """
    i = 0
    while i < len(aggregation_tree["aggregators"]) and aggregation_tree["aggregators"][i]["uri"] != aggregator_uri:
        i += 1
    if i < len(aggregation_tree["aggregators"]):
        return aggregation_tree["aggregators"][i]
    return None


def follow_aggregation_tree(aggregation_tree, aggregator_uri) -> list[str]:
    """
    Follow the aggregation tree starting from a given aggregator URI.

    Parameters:
        aggregation_tree (dict): The aggregation tree structure.
        aggregator_uri (str): The URI of the starting aggregator.
    Returns:
        list[str]: A list of all aggregator URIs that can be reached from the starting aggregator.
    """
    agg_list = [aggregator_uri]
    agg = get_aggregator(aggregation_tree, aggregator_uri)
    if not(agg["top_level_aggregator"]):
        if "forward_model_to" not in agg or agg["forward_model_to"] == "":
            raise ValueError(f"Aggregator {aggregator_uri} does not have a valid 'forward_model_to' field.")
        agg_list += follow_aggregation_tree(aggregation_tree, agg["forward_model_to"])
    return agg_list


def check_aggregation_paths(aggregation_tree: dict):
    agg_paths = []
    #rule1: Each data processor should have a path to the top-level aggregator
    #checked by: follow_aggregation_tree (throws ValueError if no path exists)
    for dp in aggregation_tree["processors"]:
        for agg_uri in dp["forward_model_to"]:
            try:
                agg_list = [dp["uri"]] + follow_aggregation_tree(aggregation_tree, agg_uri)
            except ValueError as e:
                return False, str(e)
            agg_paths.append(agg_list)

    #rule2: each top-level-aggregator should be one singleton object
    for i in range(1, len(agg_paths)):
        if agg_paths[i][-1] != agg_paths[0][-1]:
            return False, "Top-level aggregators are not singletons."
    return True, "All aggregation paths are valid."